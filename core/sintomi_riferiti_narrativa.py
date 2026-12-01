# -*- coding: utf-8 -*-
"""
Narrativa fluida e cronologica per ``descrizione_sintomi`` / Sintomi riferiti.

S-NARR-01: ordine cronologico, distretti, dedup.
S-NARR-02: solo sintomi riferiti dal paziente; prosa continua, facile lettura.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

# Frammenti ASR / tag distretto senza predicato clinico
_RX_FRAMMENTO_ASR = re.compile(
    r"(?i)^("
    r"più\s+a\s+(?:sinistra|destra)\s+\w+\s*$|"
    r"randomici\s+e\s+non\s+mensili\s+\w+\s*$|"
    r"talvolta\s+in\s+concomitanza[^.!?]{0,40}$|"
    r"(?:cervical\w*|lombare|mandibol\w*)\s*:\s*il\s+ciclo\s*$"
    r")"
)
_RX_INCOMPLETA = re.compile(
    r"(?i)(?:a\s+causa\s+del|fastidio\s+al|dolore\s+al)\s*[,:]?\s*$"
)
_RX_VERBO_CLINICO = re.compile(
    r"(?i)\b("
    r"dolor\w*|fastid\w*|limitaz\w*|blocc\w*|impossibil\w*|difficolt\w*|"
    r"rigid\w*|insort\w*|peggior\w*|miglior\w*|brux\w*|cefale\w*|mal\s+di\s+testa|"
    r"serrament\w*|grignament\w*|valutat\w*|accentuat\w*|persist\w*|operat\w*"
    r")\b"
)
_RX_DATA_EVENTO = re.compile(
    r"(?i)\b("
    r"\d{1,2}\s+(?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|"
    r"settembre|ottobre|novembre|dicembre)|"
    r"28\s+dicembre|dicembre|gennaio|"
    r"circa\s+\d+\s+(?:settiman\w*|mes\w*|ann\w*)|"
    r"da\s+(?:circa\s+)?\d+|"
    r"quasi\s+un\s+mese|"
    r"insort\w+|insorgen\w+|post[\s-]?massagg\w*|dopo\s+(?:un\s+)?massagg\w*"
    r")\b"
)
_RX_VAS_SCALA = re.compile(
    r"(?i)(?:"
    r"(?:valutat[oa]|intensit[aà]|riferit[oa])\s+(?:a\s+)?)?"
    r"(\d+\s*[-–/]\s*\d+|\d+)\s*/\s*10"
)
_RX_VAS_ORPHAN = re.compile(
    r"(?i)^(?:dolore\s+)?(?:\d+\s*[-–/]\s*\d+|\d+)\s*/\s*10"
)

_DISTRETTI: Tuple[Tuple[str, re.Pattern[str], int], ...] = (
    # Più specifici prima (il primo match in _classifica_distretto vince nel loop).
    (
        "attivita",
        re.compile(
            r"(?i)\b(?:"
            r"equitaz\w*|lezion\w*\s+(?:di\s+)?equitaz|comand\w*\s+a\s+cavallo|"
            r"palestra|allenament\w*|attivit[aà]\s+(?:sportiv\w*|in\s+palestra)|"
            r"sollecitaz\w*\s+(?:da\s+)?lavor\w*|lavor\w*\s+fisic\w*"
            r")\b"
        ),
        -2,
    ),
    ("coccige", re.compile(r"(?i)\b(coccig\w*|coccige)\b"), 1),
    (
        "sacroiliaca",
        re.compile(r"(?i)\b(sacroiliac\w*|sacro[\s-]?iliac\w*|iliac\w*|si\s+joint)\b"),
        0,
    ),
    (
        "lombare",
        re.compile(r"(?i)\b(lomb\w*|schiena(?!\s+alta)|sacral\w*|accavall\w*|calzin\w*|fianco)\b"),
        0,
    ),
    (
        "anca_coscia",
        re.compile(
            r"(?i)\b(anca\b|coscia|glute\w*|trocantere|piriforme|sciatic\w*|inguine)\b"
        ),
        1,
    ),
    ("ginocchio", re.compile(r"(?i)\b(ginocch\w*|squat\w*|saltell\w*|valgism\w*|rotul\w*)"), 3),
    (
        "piede",
        re.compile(
            r"(?i)\b(piede|piedi|caviglia|tallone|dito\s+del\s+piede|plantare|"
            r"malleol\w*|fascit\w*|vescicola|vescica|alluce|metatars\w*|avampied)\b"
        ),
        4,
    ),
    (
        "cervicale",
        re.compile(r"(?i)\b(cervic\w*|collo\b|ciclo\s+mestru|movimento\s+della\s+testa)\b"),
        2,
    ),
    (
        "spalla",
        re.compile(r"(?i)\b(spalla|scapol\w*|clavicol\w*|sovraspin\w*|pettora\w*|cintura\s+scapol)\b"),
        2,
    ),
    (
        "dorsale",
        re.compile(r"(?i)\b(dorsal\w*|tra\s+le\s+scapole|torace|para\-?vertebrale\s+dorsal)\b"),
        2,
    ),
    (
        "arto_superiore",
        re.compile(r"(?i)\b(braccio|avambraccio|gomito|polso|mano\b|dit[oa]\s+della\s+mano)\b"),
        3,
    ),
    (
        "cefalea_atm",
        re.compile(
            r"(?i)\b(testa|cefale\w*|brux\w*|mascell\w*|mastic\w*|digrign\w*|atm\b|mandibol\w*|emicran)\b"
        ),
        4,
    ),
    (
        "addome",
        re.compile(r"(?i)\b(addom\w*|intestin\w*|digestiv\w*|stipsi|gonfiore\s+addominale)\b"),
        5,
    ),
    ("generale", re.compile(r"."), 9),
)

# Contenuto vietato in Sintomi riferiti (anamnesi, O, piano, referti — S-NARR-02)
_RX_FUORI_SINTOMI_RIFERITI = re.compile(
    r"(?i)\b("
    r"esame\s+obiettivo|valutazione\s+funzionale|palpazion\w*|in\s+seduta|"
    r"evidenziato\s+rigidit|evidenziato\s+tensione|"
    r"rigidit[aà]\s+(?:dell['\u2019]?\s*)?alluce|alluce\s+rigid[oa]|hallux\s+rigid\w*|"
    r"funzione\s+di\s+spinta|limitazione\s+(?:della\s+)?(?:funzione\s+di\s+)?spinta|"
    r"prossimi\s+passi|piano\s+terapeutic|modulare\s+la\s+condizione|"
    r"sedute\s+di\s+trattamento|"
    r"discopatia|protrusione|verticalizzazione|calcificazione\s+del\s+tendine|"
    r"\brm\s+\w+|comorbidit|terapia\s+cronica|aritmia|labcopsi|"
    r"farmaci\s+per\s+regolare|utilizzo\s+di\s+bite\s+notturno\s+per|"
    r"trattamento\s+osteopatic|migliorato\s+dopo\s+trattamento\s+(?:osteopatic|specialist)|"
    r"esercizi\s+specifici\s+\(|"
    r"mobilit[aà]\s+ridotta[\s-]?sacrale|"
    r"reperti\s+obiettivi\s+chiave|problema\s+dominante\s*:|"
    r"componente\s+neuro[\s-]?infiammator|precedenti\s+trattamenti\s*:"
    r")\b"
)

_RX_PREFISSO_RIFERIMENTO = re.compile(
    r"(?i)^(?:il\s+paziente\s+riferisce(?:\s+anche)?|riferisce(?:\s+inoltre)?|"
    r"attualmente\s+il\s+paziente\s+riferisce)\s+[,;]?\s*"
)
# Verbi meta di voce paziente che non devono mai restare dopo «motivo di consulto» / «Riferisce»
_RX_VERBO_META_VOCE = (
    r"(?:(?:il\s+|la\s+)?paziente\s+)?"
    r"(?:riferisce|descrive|lamenta|segnala|presenta|denuncia|accusa|nota|racconta|"
    r"indica|riporta)\s+"
)
# Dopo «motivo di consulto» lo stack malato è descrive/lamenta/… — non il «riferisce» canonico
_RX_VERBO_META_DOPO_MOTIVO = (
    r"(?:(?:il\s+|la\s+)?paziente\s+)?"
    r"(?:descrive|lamenta|segnala|presenta|denuncia|accusa|nota|racconta|"
    r"indica|riporta|(?:il\s+|la\s+)?paziente\s+riferisce)\s+"
)
_RX_DOPPIO_MOTIVO_CONSULTO = re.compile(
    r"(?i)(?:^|(?<=[.!?]\s))"
    r"(?:(?:il\s+|la\s+)?paziente\s+)?"
    r"riferisce\s+come\s+motivo\s+di\s+consulto\s+"
    + _RX_VERBO_META_VOCE
)
_RX_MOTIVO_POI_VERBO = re.compile(
    r"(?i)(come\s+motivo\s+di\s+consulto)\s+" + _RX_VERBO_META_DOPO_MOTIVO
)
_RX_MOTIVO_RIFERISCE_POI_VERBO = re.compile(
    r"(?i)(come\s+motivo\s+di\s+consulto\s+riferisce)\s+"
    r"(?:descrive|lamenta|segnala|presenta|denuncia|accusa|nota|racconta|"
    r"indica|riporta|riferisce)\s+"
)
_RX_RIFERISCE_POI_VERBO = re.compile(
    r"(?i)\briferisce\s+"
    r"(?:descrive|lamenta|segnala|presenta|denuncia|accusa|nota|racconta|"
    r"indica|riporta)\s+"
)
_RX_E_COME_MOTIVO_INLINE = re.compile(r"(?i)\s+e\s+come\s+motivo\s+di\s+consulto\s+")
_RX_RIPRESENTAZIONE_GIORNI = re.compile(
    r"(?i)(?:,\s*)?ripresentat\w*\s+dopo\s+(?:circa\s+)?(\d+)\s+giorn\w*"
)
_RX_ARTEFATTO_ALTRO_CENTRO = re.compile(
    r"(?i)(?:"
    r"\(\s*migliorat\w*\s+rispetto\s+(?:a\s+)?(?:\(\s*)?altro\s+centro\s*\)?\s*\)|"
    r"migliorat\w*\s+rispetto\s+(?:a\s+)?\(\s*altro\s+centro\s*\)|"
    r"migliorat\w*\s+rispetto\s+alla\s+gestione\s+in\s+altro\s+centro|"
    r"\(\s*altro\s+centro\s*\)"
    r")"
)


def depura_artefatti_privacy_altro_centro(text: str) -> str:
    """
    Rimuove segnaposto privacy «(altro centro)» e confronti malformati in S.
    Il placeholder non va espanso in prosa clinica né interpretato come altro operatore.
    """
    t = re.sub(r"\s+", " ", str(text or "").strip())
    if not t:
        return ""
    t = _RX_ARTEFATTO_ALTRO_CENTRO.sub("", t)
    t = re.sub(r"(?i),\s*migliorat\w*\s+rispetto\s*,", ",", t)
    t = re.sub(r"(?i)\bmigliorat\w*\s+rispetto\s*,", "", t)
    t = re.sub(r"\(\s*\)", "", t)
    t = re.sub(r"\s+,", ",", t)
    t = re.sub(r",\s*,", ", ", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    t = re.sub(r"\s+\.", ".", t)
    return t.strip()
_RX_JUNK_ASR_INLINE = re.compile(
    r"(?i)\b("
    r"un\s+pochin\w+\s+forte|"
    r"non\s+frequente|non\s+mensil\w*|randomic\w*|"
    r"nella\s+parte(?!\s+(?:destra|sinistra\b))|"
    r"^soprattutto\s+all['\u2019]?addormentamento\.?$"
    r")\b"
)
_RX_VERBI_META_DOPO_ANCHE = (
    r"(?:riferisce|descrive|lamenta|segnala|presenta|denuncia|accusa|nota|"
    r"racconta|indica|riporta)"
)
_RX_RIFERISCE_ANCHE_DOPPIO = re.compile(
    rf"(?i)\briferisce\s+(?:anche|inoltre)\s+{_RX_VERBI_META_DOPO_ANCHE}\s*,?\s*"
)
_RX_MENZIONATO_COME_FONTE = re.compile(
    r"(?i)(?:(?<=[.!?]\s)|^)"
    r"(?:riferisce\s+(?:anche|inoltre)\s+)?"
    r"(?P<sub>(?:il|la|lo|l['\u2019])\s+[^.]{2,55}?)\s+"
    r"è\s+(?:menzionat|indicat|descritt|riportat)[oa]\s+come\s+"
    r"(?:fonte\s+di\s+|origine\s+di\s+)?"
    r"(?P<fonte>[^.,]{3,90}?)"
    r"(?P<coda>(?:,\s*)?(?:ma\s+)?(?:che\s+)?non\s+è\s+(?:il|il\s+suo)\s+"
    r"focus\s+(?:attuale|principale|clinico))?"
    r"(?=[.]|$)"
)
_RX_FOCUS_ATTUALE_META = re.compile(
    r"(?i)(?:,\s*)?(?:ma\s+)?(?:che\s+)?non\s+è\s+(?:il|il\s+suo)\s+"
    r"focus\s+(?:attuale|principale|clinico)\b"
)


def _prep_a_su_sn(np: str) -> str:
    """«il ginocchio operato» → «al ginocchio operato»."""
    s = re.sub(r"\s+", " ", str(np or "").strip())
    if not s:
        return ""
    if re.match(r"(?i)^il\s+", s):
        return "al " + re.sub(r"(?i)^il\s+", "", s)
    if re.match(r"(?i)^lo\s+", s):
        return "allo " + re.sub(r"(?i)^lo\s+", "", s)
    if re.match(r"(?i)^la\s+", s):
        return "alla " + re.sub(r"(?i)^la\s+", "", s)
    if re.match(r"(?i)^l['\u2019]", s):
        return "all'" + s[2:]
    if re.match(r"(?i)^i\s+", s):
        return "ai " + re.sub(r"(?i)^i\s+", "", s)
    if re.match(r"(?i)^le\s+", s):
        return "alle " + re.sub(r"(?i)^le\s+", "", s)
    return "a " + s


def _riscrivi_menzionato_come_fonte(m: re.Match[str]) -> str:
    sub = (m.group("sub") or "").strip(" ,;")
    fonte = (m.group("fonte") or "").strip(" ,;")
    coda = m.group("coda") or ""
    if not fonte:
        return m.group(0)
    pezzo = f"Riferisce anche {fonte} {_prep_a_su_sn(sub)}".strip()
    if coda:
        pezzo += ", che però non è il problema principale"
    return pezzo


def riduci_ripetizione_attribuzione_voce(text: str) -> str:
    """
    Evita la litania «Riferisce… Riferisce anche… Riferisce anche…».

    Solo la **prima frase** può tenere l’attribuzione (motivo / riferisce);
    le successive diventano «Segnala inoltre», «Nota…», o partono dal complemento.
    """
    t = re.sub(r"\s+", " ", str(text or "").strip())
    if not t:
        return ""
    parti = [p.strip() for p in re.split(r"(?<=[.!?])\s+", t) if p.strip()]
    if len(parti) < 2:
        return t

    _rx_attr = re.compile(
        r"(?i)^(?:come\s+motivo\s+di\s+consulto\s+)?"
        r"riferisce(?:\s+(?:anche|inoltre))?(?:,)?\s*"
    )
    alternate = ("Segnala inoltre ", "Nota anche ", "Aggiunge ")
    alt_i = 0
    out: List[str] = []

    for i, p in enumerate(parti):
        m = _rx_attr.match(p)
        if not m:
            out.append(p)
            continue
        # Prima frase del blocco: lascia l’attribuzione (motivo o riferisce)
        if i == 0:
            out.append(p)
            continue
        rest = p[m.end() :].strip()
        # Se restava cornice motivo dopo «Riferisce …»
        rest = re.sub(
            r"(?i)^(?:come\s+motivo\s+di\s+consulto\s+)+(?:riferisce\s+)?",
            "",
            rest,
        ).strip()
        if not rest:
            continue
        # «…, soprattutto / al risveglio…» → niente secondo «riferisce»
        if re.match(
            r"(?i)^(soprattutto|in\s+particolare|talvolta|spesso|a\s+volte|"
            r"al\s+risveglio|dopo\b|durante\b|quando\b|la\s+mattina|la\s+sera)\b",
            rest,
        ):
            if re.search(
                r"(?i),\s*(una|un|il|la|l['\u2019])\s+"
                r"(?:sensazione|fastidio|dolore|bruciore|parestesia|rigid)",
                rest,
            ):
                rest2 = re.sub(
                    r"(?i),\s*((?:una|un|il|la|l['\u2019])\s+"
                    r"(?:sensazione|fastidio|dolore|bruciore|parestesia)\b)",
                    r", nota \1",
                    rest,
                    count=1,
                )
                frase = rest2[0].upper() + rest2[1:] if rest2 else rest2
            else:
                frase = "Nota " + (
                    rest[0].lower() + rest[1:] if rest[0].isupper() else rest
                )
        else:
            pref = alternate[alt_i % len(alternate)]
            alt_i += 1
            corpo = rest[0].lower() + rest[1:] if rest[0].isupper() else rest
            frase = pref + corpo
        if frase and not frase.endswith((".", "!", "?")):
            if p.endswith((".", "!", "?")):
                frase += p[-1]
            else:
                frase += "."
        out.append(frase)

    joined = " ".join(out)
    joined = re.sub(r"\s{2,}", " ", joined).strip()
    joined = re.sub(r"\.\s*\.", ".", joined)
    return joined


def ripara_attribuzione_e_meta_sintomi(text: str) -> str:
    """
    Ripara stack e meta-linguaggio tipici del racconto S:
    «riferisce anche riferisce», «X è menzionato come fonte di…», «non è il focus attuale».
    """
    t = re.sub(r"\s+", " ", str(text or "").strip())
    if not t:
        return ""
    # Doppia attribuzione: «Riferisce anche riferisce, …»
    t = _RX_RIFERISCE_ANCHE_DOPPIO.sub("riferisce anche ", t)
    t = re.sub(r"(?i)\briferisce\s+riferisce\b", "riferisce", t)
    # «Riferisce anche soprattutto…» → virgola dopo anche
    t = re.sub(
        r"(?i)\briferisce\s+anche\s+"
        r"(soprattutto|in\s+particolare|talvolta|spesso|a\s+volte)\b",
        r"riferisce anche, \1",
        t,
    )
    # Meta «è menzionato come fonte di fastidio…»
    t = _RX_MENZIONATO_COME_FONTE.sub(_riscrivi_menzionato_come_fonte, t)
    # Residui «focus attuale» non già assorbiti
    t = _RX_FOCUS_ATTUALE_META.sub(", che però non è il problema principale", t)
    t = re.sub(r"(?i)\bè\s+menzionat[oa]\s+come\s+(?:fonte\s+di\s+)?", "", t)
    # Maiuscola dopo punto
    t = re.sub(
        r"(?<=[.!?]\s)(riferisce)\b",
        lambda m: m.group(1).capitalize(),
        t,
    )
    t = re.sub(r"\s+,", ",", t)
    t = re.sub(r",\s*,+", ", ", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    t = riduci_ripetizione_attribuzione_voce(t)
    return t


def depura_meta_incipit_sintomi(text: str) -> str:
    """
    Ripulisce incipit ridondanti e meta-frasi nel Racconto del paziente
    (es. «Riferisce come motivo… paziente riferisce/descrive…», «Descrive» a inizio frase).
    """
    t = re.sub(r"\s+", " ", str(text or "").strip())
    if not t:
        return ""
    # Stack «motivo di consulto» + verbo meta (descrive/riferisce/lamenta/…)
    t = _RX_DOPPIO_MOTIVO_CONSULTO.sub("Come motivo di consulto riferisce ", t)
    t = _RX_MOTIVO_POI_VERBO.sub(r"\1 ", t)
    t = re.sub(
        r"(?i)^(?:il\s+motivo\s+di\s+consulto\s+di\s+questa\s+seduta\s+è\s+)"
        r"(?:(?:riferisce\s+)?come\s+motivo\s+di\s+consulto\s+(?:riferisce\s+)?)?",
        "Il motivo di consulto di questa seduta è ",
        t,
    )
    t = re.sub(
        r"(?i)(il\s+motivo\s+di\s+consulto\s+di\s+questa\s+seduta\s+è)\s+"
        + _RX_VERBO_META_VOCE,
        r"\1 ",
        t,
    )
    t = re.sub(r"(?i)\b(?:il\s+|la\s+)?paziente\s+riferisce\s+", "", t)
    t = ripara_attribuzione_e_meta_sintomi(t)
    # Meta narrativa: «Dal colloquio emerge che come motivo…» / «…che riferisce…»
    t = re.sub(
        r"(?i)^(?:dal\s+colloquio\s+emerge\s+che|emerge\s+dal\s+colloquio\s+che)\s+",
        "",
        t,
    ).strip()
    t = re.sub(
        r"(?i)(?<=[.!?]\s)(?:dal\s+colloquio\s+emerge\s+che|emerge\s+dal\s+colloquio\s+che)\s+",
        "",
        t,
    )
    t = re.sub(r"(?i)\briferisce\s+riferisce\b", "riferisce", t)
    t = _RX_RIFERISCE_POI_VERBO.sub("riferisce ", t)
    # Stack errati in apertura (senza forzare «Riferisce» su tutta la prosa).
    t = re.sub(
        r"(?i)^(?:riferisce\s+)?(?:il\s+|la\s+)?paziente\s+"
        r"(?:lamenta|riferisce|segnala|descrive|presenta|denuncia|accusa|nota|racconta)\s+",
        "Riferisce ",
        t,
    )
    t = re.sub(
        r"(?i)^riferisce\s+(?:lamenta|segnala|descrive|presenta|denuncia|accusa|nota|racconta)\s+",
        "Riferisce ",
        t,
    )
    t = re.sub(
        r"(?i)^riferisce\s+(?:il\s+|la\s+)?paziente\s+",
        "Riferisce ",
        t,
    )
    # Ripeti: strip verbo dopo «come motivo di consulto»
    t = _RX_MOTIVO_POI_VERBO.sub(r"\1 ", t)
    t = re.sub(
        r"(?i)(?<=[.!?])\s+Descrive\s+(una|un|il|la|l['\u2019])\s*",
        r" Riferisce anche \1 ",
        t,
    )
    t = re.sub(
        r"(?i)(?<=[.!?])\s+descrive\s+(una|un|il|la|l['\u2019])\s*",
        r" Riferisce anche \1 ",
        t,
    )
    t = re.sub(r"['\u2018]([^'\u2019]{2,40})['\u2019]", r"\1", t)
    t = re.sub(
        r"(?i)come se la parte fosse\s+addormentat[oa]",
        "con sensazione di addormentamento della parte",
        t,
    )
    t = re.sub(
        r"(?i)\bcon sensazione di forte\s+indolenzimento\b",
        "con marcato indolenzimento",
        t,
    )
    t = re.sub(r"(?i)(,\s*con sensazione di[^,;.]{3,60}),\s*con sensazione di", r"\1 e", t)
    t = re.sub(r"\s+,", ",", t)
    t = re.sub(r"\.\s*\.", ".", t)
    t = depura_artefatti_privacy_altro_centro(t)
    t = riconcilia_cronologia_sintomi_riferiti(t)
    # Dopo le altre depurazioni: follow-up ≠ motivo di consulto ripetuto
    try:
        from core.assessment_motivo_seduta import normalizza_prosa_s_motivo_vs_followup

        t = normalizza_prosa_s_motivo_vs_followup(t)
    except Exception:
        pass
    # Ultimo passaggio: esposizione corretta + no stack residui
    t = _RX_MOTIVO_POI_VERBO.sub(r"\1 ", t)
    t = _RX_MOTIVO_RIFERISCE_POI_VERBO.sub(r"\1 ", t)
    t = _RX_RIFERISCE_POI_VERBO.sub("riferisce ", t)
    t = re.sub(r"(?i)\briferisce\s+riferisce\b", "riferisce", t)
    try:
        from core.assessment_motivo_seduta import risistema_esposizione_motivo_consulto

        t = risistema_esposizione_motivo_consulto(t)
    except Exception:
        pass
    # Ultimo passaggio: doppia attribuzione / meta «menzionato / focus»
    t = ripara_attribuzione_e_meta_sintomi(t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    return t.strip()


def riconcilia_cronologia_sintomi_riferiti(text: str) -> str:
    """
    Corregge errori cronologici nel racconto evolutivo (es. «insorto dopo trattamento»
    quando il sintomo era migliorato e poi si è ripresentato; doppio blocco coscia).
    """
    t = re.sub(r"\s+", " ", str(text or "").strip())
    if not t:
        return ""
    t = re.sub(
        r"(?i)^riferisce\s+in\s+valutazione(?:\s+evolutiva)?\s*,?\s*",
        "Riferisce ",
        t,
    )
    has_recurrence = bool(
        re.search(r"(?i)\b(?:ripresent\w*|recidiv\w*|si\s+è\s+ripresent)", t)
    )
    has_benefit = bool(
        re.search(
            r"(?i)\b(?:efficace|beneficio|migliorat\w*|inizialmente\s+efficace|"
            r"con\s+iniziale\s+beneficio)",
            t,
        )
    )
    if has_recurrence or has_benefit:
        t = re.sub(
            r"(?i)\binsort[oa]\s+dopo\s+trattamento",
            "con iniziale beneficio dopo trattamento",
            t,
        )
    m_split = _RX_E_COME_MOTIVO_INLINE.search(t)
    if m_split and has_recurrence:
        head = t[: m_split.start()].strip().rstrip(",;")
        tail = t[m_split.end() :].strip().rstrip(".")
        if re.search(r"(?i)\bcoscia\b", head) and re.search(r"(?i)\bcoscia\b", tail):
            head_work = re.sub(r"\([^)]*altro centro[^)]*\)", "", head)
            head_work = depura_artefatti_privacy_altro_centro(head_work)
            head_work = _RX_RIPRESENTAZIONE_GIORNI.sub("", head_work)
            head_work = re.sub(r"(?i),\s*ma\s*$", "", head_work).strip()
            head_work = re.sub(r"(?i)^riferisce\s*,?\s*con\s+", "Riferisce ", head_work)
            head_work = re.sub(r"(?i)^riferisce\s+con\s+", "Riferisce ", head_work)
            sintomo_m = re.search(
                r"(?i)(dolore\s+e\s+bruciore\s+alla\s+coscia(?:\s+sinistra)?)",
                head_work + " " + tail,
            )
            nucleo = sintomo_m.group(1) if sintomo_m else "dolore e bruciore alla coscia"
            if re.search(r"(?i)parestes", tail) and not re.search(r"(?i)parestes", nucleo):
                nucleo = f"{nucleo} con parestesia"
            if re.search(r"(?i)sinistr", tail + head) and "sinistr" not in nucleo.lower():
                nucleo = re.sub(r"(?i)\bcoscia\b", "coscia sinistra", nucleo, count=1)
            tratt_m = re.search(
                r"(?i)(?:beneficio|efficace)\s+dopo\s+trattamento\s+"
                r"(?:mirato\s+)?(?:su\s+)?([^,;.]+)",
                tail,
            )
            if not tratt_m:
                tratt_m = re.search(
                    r"(?i)trattamento\s+(?:mirato\s+)?(?:su\s+)?"
                    r"([^,;.]+(?:psoas|fascia\s+iliaca)[^,;.]*)",
                    tail,
                )
            if not tratt_m:
                tratt_m = re.search(
                    r"(?i)((?:psoas|fascia\s+iliaca)[^,;.]*(?:sinistr\w*|destr\w*)?)",
                    tail,
                )
            tratt_clause = ""
            if tratt_m:
                target = tratt_m.group(1).strip()
                target = re.sub(r"(?i)^su\s+", "", target)
                target = re.sub(r"(?i)^dopo\s+trattamento\s+", "", target)
                tratt_clause = (
                    f"; il trattamento mirato su {target} è stato inizialmente efficace"
                )
            rip_m = _RX_RIPRESENTAZIONE_GIORNI.search(t)
            rip_clause = (
                f", con ripresentazione del quadro dopo circa {rip_m.group(1)} giorni"
                if rip_m
                else ""
            )
            t = f"Riferisce {nucleo}{tratt_clause}{rip_clause}."
    if has_recurrence or has_benefit:
        seen_rip = False

        def _dedup_rip(match: re.Match[str]) -> str:
            nonlocal seen_rip
            if seen_rip:
                return ""
            seen_rip = True
            return match.group(0)

        t = _RX_RIPRESENTAZIONE_GIORNI.sub(_dedup_rip, t)
    t = re.sub(r"\s+,", ",", t)
    t = re.sub(r",\s*,", ", ", t)
    t = re.sub(r"\s{2,}", " ", t).strip()
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    return t.strip()


def _strip_asr_inline(s: str) -> str:
    """Rimuove residui colloquiali/ASR dentro una frase o riga."""
    if not (s or "").strip():
        return ""
    t = str(s)
    t = re.sub(r"(?i)\ba\s+seguito\s+di\s+un\s+massaggio\s+un\s+pochin\w+\s+forte", "dopo un massaggio intenso", t)
    t = re.sub(r"(?i)\bmassaggio\s+un\s+pochin\w+\s+forte\b", "massaggio intenso", t)
    t = re.sub(r"(?i)\ba\s+seguito\s+di\s+un\s+massaggio\s+intenso\b", "dopo un massaggio intenso", t)
    t = re.sub(r"(?i),\s*con\s+nella\s+parte\s+e\s+", ", con ", t)
    t = re.sub(r"(?i)\bcon\s+nella\s+parte\s+e\s+", "con ", t)
    t = re.sub(r"(?i),\s*nella\s+parte\s*,?\s*", ", ", t)
    t = re.sub(
        r"(?i),\s*non\s+frequente,?\s*non\s+mensil\w*,?\s*randomic\w*,?\s*",
        ", ",
        t,
    )
    t = re.sub(
        r"(?i)\brigidit\w+\s+e\s+dolore\s+lato\s+(destra|sinistra|destro|sinistro)",
        r"rigidità e dolore sul lato \1",
        t,
    )
    t = re.sub(
        r"(?i)\(valutat[oa]\s+(\d+\s*[-–/]\s*\d+|\d+)\s*/\s*10\)",
        r"(intensità \1/10)",
        t,
    )
    t = re.sub(
        r"(?i)\brigidit\w+\s+percepita\s+nella\s+regione\s+cranio[\s-]?cervicale\b",
        "Rigidità cervicale percepita",
        t,
    )
    t = re.sub(
        r"(?i)^fastidio\s+al\s+ginocchio\s+(?!durante\b)(saltell\w*)",
        r"Fastidio al ginocchio durante \1",
        t,
    )
    t = re.sub(
        r"(?i)^(mal\s+di\s+testa\s+occasionale)\s*,[^.]*?(serramento\s+della\s+mascella\s*\(\s*bruxismo\s*\))",
        r"Cefalea occasionale e bruxismo con serramento mandibolare",
        t,
    )
    t = re.sub(
        r"(?i)(bruxismo\s+con\s+serramento\s+mandibolare|serramento\s+della\s+mascella\s*\(\s*bruxismo\s*\))"
        r"\s*\.\s*soprattutto\s+all['\u2019]?addormentamento\.?",
        r"bruxismo con serramento mandibolare soprattutto durante il sonno",
        t,
    )
    t = re.sub(r"\s{2,}", " ", t)
    t = re.sub(r"\s+,", ",", t)
    t = re.sub(r",\s*,", ",", t)
    return t.strip(" ,;.")


def prosa_contiene_junk_asr(text: str) -> bool:
    return bool(_RX_JUNK_ASR_INLINE.search(str(text or "")))


def depura_asr_prosa_sintomi(text: str) -> str:
    """Depura prosa già composta (DB/UI) da frammenti ASR e ripetizioni inline."""
    if not (text or "").strip():
        return ""
    if re.search(
        r"(?i)\b("
        r"rispetto\s+alla\s+seduta\s+precedente|seduta\s+precedente|"
        r"riferisce\s+ancora|miglioramento\s+parziale\s+del\s+dolore"
        r")\b",
        text,
    ):
        return _strip_asr_inline(text).strip()
    frasi: List[str] = []
    pending_brux = False
    for chunk in re.split(r"(?<=[.!?])\s+", text.strip()):
        chunk = chunk.strip()
        if not chunk:
            continue
        low = chunk.lower()
        if re.match(r"(?i)^soprattutto\s+all['\u2019]?addormentamento", chunk):
            if frasi and re.search(r"(?i)\b(brux|mascell|serrament)", frasi[-1]):
                frasi[-1] = re.sub(
                    r"(?i)(bruxismo\s+con\s+serramento\s+mandibolare|"
                    r"serramento\s+della\s+mascella\s*\(\s*bruxismo\s*\)|bruxismo)\.?$",
                    "bruxismo con serramento mandibolare soprattutto durante il sonno",
                    frasi[-1].rstrip("."),
                )
            else:
                frasi[-1] = (
                    f"{frasi[-1].rstrip('.')}, soprattutto durante l'addormentamento"
                )
            continue
        if re.match(r"(?i)^(non\s+frequente|non\s+mensil\w*|randomic\w*)\.?$", chunk):
            continue
        chunk = _strip_asr_inline(chunk)
        chunk = _dedup_clausole_frase(chunk) if ", con " in chunk.lower() else chunk
        if not chunk:
            continue
        if re.match(r"(?i)^mal\s+di\s+testa\s+occasionale\s*,", chunk) and "bruxismo" in low:
            chunk = re.sub(
                r"(?i)^mal\s+di\s+testa\s+occasionale\s*,[^.]*?"
                r"serramento\s+della\s+mascella\s*\(\s*bruxismo\s*\)\.?$",
                "Cefalea occasionale e bruxismo con serramento mandibolare",
                chunk,
            )
        frasi.append(chunk.rstrip("."))
    if not frasi:
        return ""
    out = ". ".join(f.rstrip(".") for f in frasi if f.strip()) + "."
    return _leviga_prosa_core(out).strip()


def _pulisci_riga(raw: str) -> str:
    try:
        from core.clinical_narrative_flow import _clean_clause

        s = _clean_clause(raw)
    except Exception:
        s = re.sub(r"\s+", " ", str(raw or "").strip())
    s = re.sub(r"\s*:\s*", " ", s)
    s = re.sub(r"\s+,", ",", s)
    s = re.sub(r",\s*,", ",", s)
    s = re.sub(r"\s+a\s+causa\s+del\s*,?\s*$", "", s, flags=re.I)
    s = re.sub(r"\s{2,}", " ", s).strip(" ,;:-.")
    return s


def _is_riga_sintomo_spazzatura(line: str) -> bool:
    s = (line or "").strip()
    if not s or len(s) < 8:
        return True
    if re.search(
        r"(?i)(?:immobilit\w*\s+cervical|motivo\s+di\s+consulto|"
        r"progressiva\s+riduzione\s+dei\s+moviment|da\s+circa\s+un\s+anno)",
        s,
    ):
        return False
    if _RX_FRAMMENTO_ASR.match(s):
        return True
    if _RX_INCOMPLETA.search(s):
        return True
    if len(s) < 22 and not _RX_VERBO_CLINICO.search(s):
        return True
    if re.match(r"(?i)^(?:cervical\w*|lombare|mandibol\w*)\s*:\s*il\s+ciclo\.?$", s):
        return True
    if re.match(r"(?i)^(non\s+frequente|non\s+mensil\w*|randomic\w*|un\s+pochin\w+)\.?$", s):
        return True
    if re.match(r"(?i)^soprattutto\s+all['\u2019]?addormentamento\.?$", s):
        return True
    if re.match(r"(?i)^nella\s+parte\.?$", s):
        return True
    return False


def _normalizza_frase_sintomo(raw: str) -> str:
    """Pulizia + tono neutro (niente meta «il paziente riferisce»)."""
    s = _pulisci_riga(raw)
    if not s:
        return ""
    s = _strip_asr_inline(s)
    s = _RX_PREFISSO_RIFERIMENTO.sub("", s).strip()
    s = re.sub(r"(?i),?\s*tendenza\s+a\s+compensare\s+sulla\s+(?:destra|sinistra)\.?\s*", " ", s).strip()
    s = re.sub(r"(?i)\.?\s*rachide\s+lombare\.?\s*$", "", s).strip(" ,;.")
    s = re.sub(r"(?i)\(ginocchio\s+(?:destro|sinistro)\)\s*:?\s*", "", s)
    s = re.sub(r"(?i)\bfastidio\s+al\s+negli\b", "fastidio negli", s)
    m = re.match(
        r"(?i)^fastidio\s+al\s+ginocchio\s+(sinistr\w*|destr\w*)\s+(saltell\w*|squat\w*)",
        s,
    )
    if m:
        lato, _mov = m.group(1), m.group(2)
        s = f"Fastidio al ginocchio {lato} durante saltelli o squat profondi"
    elif re.match(r"(?i)^fastidio\s+al\s+ginocchio", s) and re.search(
        r"(?i)\b(saltell|squat)", s
    ):
        if not re.search(r"(?i)\bdurante\b", s):
            s = re.sub(
                r"(?i)^(fastidio\s+al\s+ginocchio\s+(?:sinistr\w*|destr\w*))\s+",
                r"\1 durante ",
                s,
            )
    s = re.sub(r"(?i)(\s+durante\s+)+", " durante ", s)
    s = re.sub(r"(?i)^(lombalgia|cefalea/atm|ginocchio|cervicalgia)\s*:\s*", "", s).strip()
    if s and s[0].islower():
        s = s[0].upper() + s[1:]
    return s


def e_solo_sintomo_riferito(line: str) -> bool:
    """True se la riga è un sintomo attuale riferito (S-NARR-02 / S-SINTOMI-01)."""
    s = _normalizza_frase_sintomo(line)
    if not s or _is_riga_sintomo_spazzatura(s):
        return False
    if re.search(
        r"(?i)(?:immobilit\w*\s+cervical\w*|motivo\s+di\s+consulto\s+primario|"
        r"progressiva\s+riduzione\s+dei\s+moviment|da\s+circa\s+un\s+anno)",
        s,
    ):
        return True
    if _RX_FUORI_SINTOMI_RIFERITI.search(s):
        return False
    try:
        from core.step1_subjective_smistamento import classifica_riga_subiettiva

        dest = classifica_riga_subiettiva(s, evolutiva=False)
        if dest != "sintomo" and not re.search(
            r"(?i)\b(immobilit\w*\s+cervical|progressiva\s+riduzione|da\s+circa\s+un\s+anno)\b",
            s,
        ):
            return False
    except Exception:
        pass
    try:
        from core.soap_step1_invariants import _RX_CONTENUTO_SINTOMO

        return bool(_RX_CONTENUTO_SINTOMO.search(s))
    except Exception:
        return bool(_RX_VERBO_CLINICO.search(s))


_RX_NUOVA_FRASE_SINTOMO = re.compile(
    r"(?i)^("
    r"dolore|fastidio|limitazione|impossibilit|blocco|cefalea|bruxismo|"
    r"lombalg|cervicalg|mal\s+di\s+testa|sensazione\s+di"
    r")\b"
)


def _is_continuazione_fragmento(prev: str, nxt: str) -> bool:
    """True se ``nxt`` continua una frase troncata, non un nuovo sintomo."""
    n = (nxt or "").strip()
    if not n:
        return False
    if _RX_NUOVA_FRASE_SINTOMO.match(n):
        return False
    if len(n) < 40:
        return True
    try:
        from core.step1_subjective_smistamento import classifica_riga_subiettiva

        return classifica_riga_subiettiva(n, evolutiva=False) == "skip"
    except Exception:
        return False


def _unisci_fragmenti_righe(righe: List[str]) -> List[str]:
    """Ripara run-on/ASR: frasi troncate con virgola, bruxismo + serraggio mandibolare."""
    out: List[str] = []
    i = 0
    raw = [str(x).strip() for x in (righe or []) if str(x).strip()]
    while i < len(raw):
        s = raw[i]
        if s.endswith(",") and i + 1 < len(raw):
            nxt = raw[i + 1].strip().lstrip(",").strip()
            if nxt and _is_continuazione_fragmento(s, nxt):
                    merged = f"{s.rstrip(',')}, {nxt}"
                    if not merged.endswith((".", "!", "?")):
                        merged += "."
                    out.append(merged)
                    i += 2
                    continue
        if re.search(r"(?i)\bbruxismo\b", s) and i + 1 < len(raw):
            nxt = raw[i + 1]
            if re.search(r"(?i)\b(serragg|mandibol|digrign)", nxt):
                merged = f"{s.rstrip('.')}, {nxt.strip().lstrip(',').strip()}"
                if not merged.endswith((".", "!", "?")):
                    merged += "."
                out.append(merged)
                i += 2
                continue
        if re.search(r"(?i)\b(bruxismo|mascell|mandibol|digrign|serrament)", s) and i + 1 < len(raw):
            nxt = raw[i + 1].strip().lstrip("-•* ").strip()
            if re.match(r"(?i)^soprattutto\s+all['\u2019]?addormentamento", nxt):
                merged = (
                    f"{s.rstrip('.')}, soprattutto durante l'addormentamento."
                )
                out.append(merged)
                i += 2
                continue
        if re.search(r"(?i)\b(bruxismo|mascell|mandibol|digrign|serrament)", s) and i + 1 < len(raw):
            nxt = raw[i + 1].strip().lstrip("-•* ").strip()
            if re.match(r"(?i)^senza\s+dolore\s+articolare", nxt):
                merged = f"{s.rstrip('.')}, {nxt.rstrip('.')}."
                out.append(merged)
                i += 2
                continue
        out.append(s)
        i += 1
    return out


def unisci_intensita_vas_su_righe(righe: List[str]) -> List[str]:
    """
    Accorpa frammenti ASR tipo «dolore 5-6/10. Rachide lombare» al sintomo del distretto.
    """
    lines = [str(x).strip() for x in (righe or []) if str(x).strip()]
    if not lines:
        return []
    vas_items: List[tuple] = []
    keep: List[str] = []
    for ln in lines:
        m = _RX_VAS_SCALA.search(ln)
        if not m:
            keep.append(ln)
            continue
        scale = re.sub(r"\s+", "", m.group(1))
        testo_sintomo = re.sub(_RX_VAS_SCALA, "", ln).strip(" ,;.-")
        if len(testo_sintomo) > 28 and re.search(
            r"(?i)\b(lombalg|dolore\s+lomb|cervical|ginocch|cefale|fastid|rigid|blocc)",
            testo_sintomo,
        ):
            keep.append(ln)
            continue
        corta = len(ln) < 60 or bool(_RX_VAS_ORPHAN.match(ln))
        if corta:
            vas_items.append((scale, ln, _classifica_distretto(ln)))
        else:
            keep.append(ln)
    for scale, _vas_ln, dist in vas_items:
        if any(scale in k and "/10" in k for k in (x.lower() for x in keep)):
            continue
        best_i: Optional[int] = None
        best_pri = 99
        for i, target in enumerate(keep):
            if _RX_VAS_SCALA.search(target):
                continue
            td = _classifica_distretto(target)
            if dist not in ("generale",) and td not in (dist, "generale"):
                continue
            if not re.search(r"(?i)\b(dolor|lombalg|fastid|rigid|blocc|cefale)", target):
                continue
            pri = _priorita_riga(target)
            if pri < best_pri:
                best_pri = pri
                best_i = i
        if best_i is not None:
            t = keep[best_i].rstrip(".")
            keep[best_i] = f"{t} (intensità {scale}/10)."
        else:
            keep.append(f"Dolore riferito con intensità {scale}/10.")
    return keep


def _classifica_distretto(line: str) -> str:
    s = str(line or "")
    try:
        from core.s_clinical_inventory import riga_e_hpi_attivita_sollecitazione

        if riga_e_hpi_attivita_sollecitazione(s):
            return "attivita"
    except Exception:
        pass
    if re.search(
        r"(?i)\b(?:equitaz\w*|lezion\w*\s+(?:di\s+)?equitaz|comand\w*\s+a\s+cavallo)\b",
        s,
    ):
        return "attivita"
    # Ordine: specifici → generali (evita che «schiena» mangia coccige/SI).
    for nome, rx, _ in _DISTRETTI:
        if nome == "generale":
            continue
        if rx.search(s):
            return nome
    return "generale"


def _priorita_riga(line: str) -> int:
    try:
        from core.step1_longitudinale import _motivo_line_priority

        return _motivo_line_priority(line)
    except Exception:
        return 5


def _priorita_gruppo(nome: str, righe: List[str]) -> Tuple[int, int, int]:
    """Ordine gruppi: motivo dominante → distretto anatomico → salienza acuta."""
    dist_ord = next((o for n, _, o in _DISTRETTI if n == nome), 9)
    pri = min(_priorita_riga(r) for r in righe) if righe else 5
    has_date = 0 if any(_RX_DATA_EVENTO.search(r) for r in righe) else 1
    if nome == "cervicale" and any(
        re.search(
            r"(?i)\b(notturn|notte|risvegli|immobilit|dominante|motivo\s+di\s+consulto)\b",
            r,
        )
        for r in righe
    ):
        dist_ord = -1
    # Piede/plantare come capo-motivo: non seppellire dietro lombare/anca
    if nome == "piede" and any(
        re.search(
            r"(?i)\b(fascit|vescicola|vescica|plantare|motivo\s+di\s+consulto|"
            r"problema\s+al\s+piede|camminat)\b",
            r,
        )
        for r in righe
    ):
        dist_ord = -1
    return (dist_ord, pri, has_date)


def _ordina_righe_interne(righe: List[str]) -> List[str]:
    """Dentro un distretto: evento/data → intensità → limitazioni funzionali."""

    def _key(r: str) -> Tuple[int, int, int]:
        has_date = 0 if _RX_DATA_EVENTO.search(r) else 1
        has_int = 0 if re.search(r"(?i)\b\d\s*[-/]\s*\d|/\s*10\b", r) else 1
        is_limit = 0 if re.search(r"(?i)\b(accavall|calzin|blocc|limitaz|rigid)", r) else 1
        return (has_date, has_int, is_limit)

    return sorted(righe, key=_key)


def _tokens_sintomo(text: str) -> set:
    try:
        from core.soap_compila_da_step1 import _sintomi_merge_tokens

        return _sintomi_merge_tokens(text)
    except Exception:
        return {
            t.lower()
            for t in re.findall(r"[a-zàèéìòù]{4,}", str(text or "").lower())
        }


def _near_dup_riga(a: str, b: str) -> bool:
    try:
        from core.step1_longitudinale import _near_duplicate_line

        return _near_duplicate_line(a, b)
    except Exception:
        ka = re.sub(r"\s+", " ", (a or "").lower())[:140]
        kb = re.sub(r"\s+", " ", (b or "").lower())[:140]
        return ka == kb or (len(ka) > 20 and ka in kb) or (len(kb) > 20 and kb in ka)


def _sem_key_riga(s: str) -> str:
    """Chiave semantica per dedup (stesso concetto, formulazione diversa)."""
    t = re.sub(r"\s+", " ", (s or "").lower())
    if re.search(r"(?i)\baccavall", t):
        return "limit:accavallare_gamba"
    if re.search(r"(?i)\bcalzin|mettere i calzini|vestiz", t):
        return "limit:calzini"
    if re.search(r"(?i)\brigid", t) and re.search(
        r"(?i)\b(destr|lato\s+destro|parte\s+destra|dx\b)", t
    ):
        return "rigid:destra"
    if re.search(r"(?i)\brigid", t) and re.search(
        r"(?i)\b(sinistr|lato\s+sinistro|parte\s+sinistra|sx\b)", t
    ):
        return "rigid:sinistra"
    if re.search(r"(?i)\b(lombalg|blocco\s+lombar)", t) and _RX_DATA_EVENTO.search(t):
        return "evento:lombare_acuto"
    if re.search(r"(?i)\bciclo\s+mestru", t):
        return "cervic:ciclo"
    if re.search(r"(?i)\bbrux|digrign|serrament.*mascell", t):
        return "atm:bruxismo"
    if re.search(r"(?i)\b(mal\s+di\s+testa|cefalea)", t):
        return "cefalea"
    return re.sub(r"[^a-zàèéìòù0-9]", "", t)[:80]


def _dedup_semantico_righe(righe: List[str]) -> List[str]:
    eventi: List[str] = []
    rest_in: List[str] = []
    for raw in righe:
        s = _normalizza_frase_sintomo(raw)
        if not s:
            continue
        if _classifica_frase_distretto(s) == "evento":
            eventi.append(s)
        else:
            rest_in.append(s)
    out: List[str] = []
    if len(eventi) >= 2:
        out.append(_merge_eventi_acuti(eventi))
    elif eventi:
        out.extend(eventi)
    seen_sem: set[str] = set()
    for s in out + rest_in:
        sk = _sem_key_riga(s)
        if sk in seen_sem:
            continue
        if any(_near_dup_riga(k, s) for k in out):
            continue
        seen_sem.add(sk)
        out.append(s)
    return out


def _estrai_data_calendario(testi: List[str]) -> str:
    for t in testi:
        m = re.search(
            r"(?i)\b\d{1,2}\s+(?:gennaio|febbraio|marzo|aprile|maggio|giugno|"
            r"luglio|agosto|settembre|ottobre|novembre|dicembre)\b",
            t,
        )
        if m:
            return m.group(0).strip()
    return ""


def _merge_eventi_acuti(eventi: List[str]) -> str:
    """Unifica blocco/lombalgia sullo stesso episodio (data/trigger)."""
    if not eventi:
        return ""
    if len(eventi) == 1:
        return _normalizza_frase_sintomo(eventi[0])
    blob = " ".join(eventi).lower()
    date_part = _estrai_data_calendario(eventi)
    has_blocco = "blocc" in blob
    has_lombalgia = "lombalg" in blob
    vas = ""
    for e in eventi:
        m = _RX_VAS_SCALA.search(e)
        if m:
            scale = re.sub(r"\s+", "", m.group(1))
            vas = f", valutata {scale}/10"
            break
    trigger = ""
    if re.search(r"(?i)\bmassagg", blob):
        trigger = "dopo un massaggio intenso"
    if has_blocco and has_lombalgia:
        if date_part:
            core = (
                f"Lombalgia acuta con episodio di blocco lombare insorto il {date_part}"
            )
        else:
            core = "Lombalgia acuta con episodio di blocco lombare"
        if trigger and trigger.lower() not in core.lower():
            core = f"{core} {trigger}"
        return (core + vas).strip()
    best = max(eventi, key=len)
    return _normalizza_frase_sintomo(best)


def _merge_limitazioni_funzionali(items: List[str]) -> str:
    blob = " ".join(items).lower()
    has_acc = "accavall" in blob
    has_calz = "calzin" in blob or "calzini" in blob
    if has_acc and has_calz:
        return (
            "Impossibilità ad accavallare la gamba e difficoltà a calzarsi i calzini"
        )
    if len(items) == 1:
        return _normalizza_frase_sintomo(items[0])
    return "; ".join(_normalizza_frase_sintomo(x) for x in items if x.strip())


def _merge_rigidita(items: List[str]) -> str:
    if not items:
        return ""
    blob = " ".join(items).lower()
    if "destr" in blob or "lato destro" in blob or "parte destra" in blob:
        return "Rigidità residua sul lato destro"
    if "sinistr" in blob or "lato sinistro" in blob or "parte sinistra" in blob:
        return "Rigidità residua sul lato sinistro"
    return _normalizza_frase_sintomo(items[0])


def _join_subordinate_clauses(clauses: List[str]) -> str:
    clean: List[str] = []
    for c in clauses:
        c = (c or "").strip().rstrip(".")
        if not c:
            continue
        if c[0].isupper():
            c = c[0].lower() + c[1:]
        clean.append(c)
    if not clean:
        return ""
    if len(clean) == 1:
        return clean[0]
    if len(clean) == 2:
        return f"{clean[0]} e {clean[1]}"
    return ", ".join(clean[:-1]) + f" e {clean[-1]}"


def _classifica_frase_distretto(f: str) -> str:
    fl = (f or "").lower()
    if re.search(
        r"(?i)\b(insort|blocco|lombalg|episod|post[\s-]?massagg|massaggio\s+forte)",
        f,
    ) and (_RX_DATA_EVENTO.search(f) or "massagg" in fl):
        return "evento"
    if re.search(r"(?i)\b(accavall|calzin|calzini|vestiz)", f):
        return "limitazione"
    if re.search(r"(?i)\brigid", f):
        return "rigidita"
    if re.search(r"(?i)\b(accavall|calzin|blocc|limitaz|impossibil|difficolt)", f):
        return "limitazione"
    return "altro"


def _costruisci_prosa_distretto(righe: List[str]) -> str:
    """Una o due frasi per distretto: evento acuto + limitazioni/rigidità subordinate."""
    from core.clinical_narrative_flow import _ensure_period

    preparate = _dedup_semantico_righe(righe)
    deduped = _dedup_righe_distretto(preparate)
    if not deduped:
        return ""
    if len(deduped) == 1:
        try:
            from core.s_clinical_inventory import riga_e_hpi_attivita_sollecitazione

            if riga_e_hpi_attivita_sollecitazione(deduped[0]):
                return _ensure_period(
                    _normalizza_frase_sintomo(deduped[0]) or deduped[0]
                )
        except Exception:
            pass
        if re.search(
            r"(?i)\b(?:equitaz\w*|lezion\w*\s+(?:di\s+)?equitaz)\b",
            deduped[0],
        ):
            return _ensure_period(_normalizza_frase_sintomo(deduped[0]) or deduped[0])

    eventi: List[str] = []
    limitazioni: List[str] = []
    rigidita: List[str] = []
    altro: List[str] = []
    for raw in deduped:
        f = _normalizza_frase_sintomo(raw)
        if not f:
            continue
        cat = _classifica_frase_distretto(f)
        if cat == "evento":
            eventi.append(f)
        elif cat == "limitazione":
            limitazioni.append(f)
        elif cat == "rigidita":
            rigidita.append(f)
        else:
            altro.append(f)

    if len(eventi) >= 2:
        eventi = [_merge_eventi_acuti(eventi)]
    if len(limitazioni) >= 2:
        limitazioni = [_merge_limitazioni_funzionali(limitazioni)]
    if len(rigidita) >= 2:
        rigidita = [_merge_rigidita(rigidita)]

    subs = [x for x in (limitazioni + rigidita) if x]
    if eventi:
        chief = _normalizza_frase_sintomo(eventi[0]).rstrip(".")
        if subs:
            return _ensure_period(f"{chief}, con {_join_subordinate_clauses(subs)}")
        if altro:
            rest = ". ".join(
                _ensure_period(_normalizza_frase_sintomo(a)).rstrip(".")
                for a in altro
                if a.strip()
            )
            return _ensure_period(f"{chief}. {rest}" if rest else chief)
        return _ensure_period(chief)

    if subs and not altro:
        if len(subs) == 1:
            return _ensure_period(subs[0])
        return _ensure_period(
            f"{_normalizza_frase_sintomo(subs[0]).rstrip('.')}, con "
            f"{_join_subordinate_clauses(subs[1:])}"
        )

    frasi = subs + altro
    if len(frasi) == 1:
        return _ensure_period(frasi[0])
    return ". ".join(
        _ensure_period(_normalizza_frase_sintomo(x)).rstrip(".")
        for x in frasi
        if x.strip()
    ) + "."


def _dedup_righe_distretto(righe: List[str]) -> List[str]:
    """Elimina righe già coperte da altre dello stesso distretto (overlap token)."""
    from core.sintomi_step1_fidelity import struttura_copre_narrativa_riga

    ordered = _ordina_righe_interne(righe)
    kept: List[str] = []
    blob = ""
    seen: set[str] = set()
    for raw in ordered:
        s = _ripara_riga_sintomo(raw) or _pulisci_riga(raw)
        if not s:
            continue
        k = re.sub(r"\s+", " ", s.lower())[:140]
        if k in seen:
            continue
        if blob and struttura_copre_narrativa_riga(blob, s, overlap=0.55):
            tok_nuovi = _tokens_sintomo(s) - _tokens_sintomo(blob)
            if not (
                tok_nuovi
                & {
                    "rigid",
                    "rigidita",
                    "rigidità",
                    "blocco",
                    "limitaz",
                    "limitazione",
                    "accavall",
                    "calzin",
                }
            ):
                continue
        if any(struttura_copre_narrativa_riga(kx, s, overlap=0.62) for kx in kept):
            continue
        # Evita ripetizione «rigidità lombare» se la rigidità è già in elenco.
        if re.search(r"(?i)\brigid", s) and any(
            re.search(r"(?i)\brigid", kx) and _classifica_distretto(kx) == _classifica_distretto(s)
            for kx in kept
        ):
            s_no_rigid = re.sub(r"(?i)\bper la rigidit[aà] lombare\b", "", s).strip(" ,;")
            s_no_rigid = re.sub(r"(?i)\brigidit[aà] lombare\b", "", s_no_rigid).strip(" ,;")
            if s_no_rigid and not struttura_copre_narrativa_riga(blob, s_no_rigid, overlap=0.5):
                s = s_no_rigid
            elif re.search(r"(?i)\brigid", s):
                tok_nuovi = _tokens_sintomo(s) - _tokens_sintomo(blob)
                if not tok_nuovi or tok_nuovi <= {"lombare", "lombare"}:
                    continue
        seen.add(k)
        kept.append(s)
        blob = " ".join(kept)
    return kept


def _compatta_frasi_distretto(frasi: List[str]) -> List[str]:
    """Rimuove ridondanze residue tra frasi dello stesso distretto."""
    from core.sintomi_step1_fidelity import struttura_copre_narrativa_riga

    out: List[str] = []
    blob = ""
    for s in frasi:
        t = _normalizza_frase_sintomo(s)
        if not t:
            continue
        if blob and struttura_copre_narrativa_riga(blob, t, overlap=0.52):
            tok_nuovi = _tokens_sintomo(t) - _tokens_sintomo(blob)
            if not (
                tok_nuovi
                & {"rigid", "rigidita", "rigidità", "blocco", "accavall", "calzin"}
            ):
                continue
        out.append(t)
        blob = " ".join(out)
    return out


def _merge_distretto_prosa(righe: List[str]) -> str:
    out = _costruisci_prosa_distretto(righe)
    if not out:
        return ""
    out = re.sub(
        r"(?i)\b(dopo\s+(?:quasi\s+un\s+mese\s+)?)dalla\s+lombalgia\b",
        r"\1dall'insorgenza",
        out,
    )
    try:
        from core.clinical_narrative_flow import normalizza_chiarezza_motivo

        out = normalizza_chiarezza_motivo(out)
    except Exception:
        pass
    return out.strip()


def _collega_paragrafi_sintomi(paragrafi: List[str]) -> str:
    """Unisce distretti: se etichettati → paragrafi separati; altrimenti prosa continua."""
    clean = [p.strip().rstrip(".") for p in (paragrafi or []) if p.strip()]
    if not clean:
        return ""
    labeled = sum(1 for p in clean if re.match(r"(?i)^[A-ZÀÈÉÌÒÙa-zàèéìòù][^:\n]{1,40}:\s*\S", p))
    if labeled >= 2 or (labeled >= 1 and len(clean) >= 2):
        # Ripristina il punto finale su ogni blocco
        return "\n\n".join(
            (p if p.endswith((".", "!", "?")) else p + ".") for p in clean
        )
    if len(clean) == 1:
        return clean[0] + "."
    out = clean[0] + "."
    for p in clean[1:]:
        p = p.strip().rstrip(".")
        if not p:
            continue
        sent = p[0].upper() + p[1:] if p and p[0].islower() else p
        out = f"{out.rstrip('.')}. {sent}."
    return re.sub(r"\.\s*\.", ".", out).strip()


def _intro_paragrafo(nome: str, testo: str, *, with_label: bool = False) -> str:
    """Con più distretti: etichetta clinica; altrimenti prosa autoesplicativa."""
    body = _normalizza_frase_sintomo(testo) or testo
    if not with_label or nome in ("generale", "attivita"):
        return body
    try:
        from core.soap_s_organizzazione import _LABEL_DISTRETTO

        label = _LABEL_DISTRETTO.get(nome) or nome.replace("_", " ").title()
    except Exception:
        label = nome.replace("_", " ").title()
    if re.match(rf"(?i)^{re.escape(label)}\s*:", body or ""):
        return body
    return f"{label}: {body}"


def _ripara_riga_sintomo(line: str) -> Optional[str]:
    """Trasforma micro-frammenti ASR in frase clinica; None se non recuperabile."""
    s = _pulisci_riga(line)
    if not s:
        return None
    m = re.match(r"(?i)^più\s+a\s+(sinistra|destra)\s+(cervical\w*)", s)
    if m:
        return f"Cervicalgia più marcata a {m.group(1).lower()}"
    m = re.match(r"(?i)^più\s+a\s+(sinistra|destra)\s+(lomb\w*)", s)
    if m:
        return f"Dolore lombare più marcato a {m.group(1).lower()}"
    if re.search(r"(?i)talvolta\s+in\s+concomitanza.*cervic", s):
        s = re.sub(r"(?i)\([^)]*\)", "", s)
        s = re.sub(r"(?i)\bcervical\w*\b", "", s).strip(" ,;:-.")
        if "ciclo" in s.lower():
            return "Cervicalgia talvolta in concomitanza con il ciclo mestruale"
    if re.search(r"(?i)\bciclo\s+mestru", s) and re.search(r"(?i)\bconcomitan", s):
        return "Cervicalgia talvolta in concomitanza con il ciclo mestruale"
    if re.match(r"(?i)^mal\s+di\s+testa\.?$", s):
        return "Cefalea occasionale"
    if re.match(r"(?i)^\(cervical\w*\)\s*:\s*episodi\s+randomici", s):
        return None
    if _is_riga_sintomo_spazzatura(s):
        return None
    return s


def filtra_righe_sintomi(righe: List[str]) -> List[str]:
    righe = _unisci_fragmenti_righe(righe or [])
    righe = unisci_intensita_vas_su_righe(righe)
    out: List[str] = []
    for raw in righe or []:
        s = _ripara_riga_sintomo(raw)
        if not s:
            s = _normalizza_frase_sintomo(raw)
        if not s or not e_solo_sintomo_riferito(s):
            continue
        out.append(s)
    return _dedup_semantico_righe(out)


def raggruppa_per_distretto(righe: List[str]) -> Dict[str, List[str]]:
    gruppi: Dict[str, List[str]] = {}
    for ln in filtra_righe_sintomi(righe):
        d = _classifica_distretto(ln)
        gruppi.setdefault(d, []).append(ln)
    if "lombare" in gruppi and "generale" in gruppi:
        rest_gen: List[str] = []
        for ln in gruppi["generale"]:
            if re.search(
                r"(?i)\brigidit\w+|(?:lato|parte)\s+(?:destra|sinistra)\b",
                ln,
            ):
                gruppi["lombare"].append(ln)
            else:
                rest_gen.append(ln)
        if rest_gen:
            gruppi["generale"] = rest_gen
        else:
            del gruppi["generale"]
    return gruppi


def compila_sintomi_riferiti_narrativa(righe: List[str]) -> str:
    """
    Compone Sintomi riferiti: prosa continua per distretto, ordine cronologico/salienza.
    """
    try:
        from core.subjective_s_gate import gate_righe_sintomi

        righe, _ = gate_righe_sintomi(list(righe or []), evolutiva=False)
    except Exception:
        pass
    pulite = filtra_righe_sintomi(righe)
    if not pulite:
        return ""

    try:
        from core.motivo_consulto_estrazione import e_riga_motivo_consulto_capo
    except Exception:
        e_riga_motivo_consulto_capo = None  # type: ignore

    capo_motivo: List[str] = []
    rest: List[str] = []
    for ln in pulite:
        if e_riga_motivo_consulto_capo and e_riga_motivo_consulto_capo(ln):
            capo_motivo.append(ln)
        else:
            rest.append(ln)
    if capo_motivo:
        parti_capo: List[str] = []
        for raw in capo_motivo:
            s = str(raw or "").strip().rstrip(".")
            if not s:
                continue
            if s[0].islower():
                s = s[0].upper() + s[1:]
            parti_capo.append(s + ".")
        testo_capo = " ".join(parti_capo)
        if rest:
            coda = _compila_sintomi_per_distretto(rest)
            if coda.strip():
                sep = " " if testo_capo.rstrip().endswith((".", "!", "?")) else ". "
                text = f"{testo_capo.rstrip('.')}.{sep}{coda.lstrip()}"
            else:
                text = testo_capo
        else:
            text = testo_capo
        text = _cornice_motivo_consulto(text, pulite)
        try:
            from core.assessment_motivo_seduta import normalizza_prosa_s_motivo_vs_followup

            text = normalizza_prosa_s_motivo_vs_followup(text)
        except Exception:
            pass
        return (text or "").strip()

    return _compila_sintomi_per_distretto(pulite)


def _compila_sintomi_per_distretto(pulite: List[str]) -> str:
    """Prosa per distretto (senza ripassare dal capo-motivo)."""
    gruppi = raggruppa_per_distretto(pulite)
    if not gruppi:
        return ""

    ordine = sorted(
        gruppi.keys(),
        key=lambda g: _priorita_gruppo(g, gruppi[g]),
    )

    paragrafi: List[str] = []
    multi = len([g for g in ordine if g != "generale"]) >= 2 or len(ordine) >= 2
    for nome in ordine:
        blocco = _merge_distretto_prosa(gruppi[nome])
        if not blocco:
            continue
        blocco = _intro_paragrafo(nome, blocco, with_label=multi)
        paragrafi.append(blocco)

    if not paragrafi:
        return ""

    text = _collega_paragrafi_sintomi(paragrafi)

    text = _compatta_ripetizioni_globali(text)
    text = _finalizza_prosa_sintomi(text)
    text = _leviga_prosa_core(text)
    text = _cornice_motivo_consulto(text, pulite)
    try:
        from core.assessment_motivo_seduta import normalizza_prosa_s_motivo_vs_followup

        text = normalizza_prosa_s_motivo_vs_followup(text)
    except Exception:
        pass
    try:
        from core.sintomi_riferiti_evolutiva import _applica_linguaggio_professionale_s

        text = _applica_linguaggio_professionale_s(text)
    except Exception:
        pass
    try:
        from core.clinical_text_orthography import normalize_clinical_italian_orthography

        text = normalize_clinical_italian_orthography(text)
    except Exception:
        pass
    return (text or "").strip()


def _dedup_clausole_frase(frase: str) -> str:
    """Rimuove clausole ripetute dentro una frase (es. doppio «con accavallare…»)."""
    f = (frase or "").strip()
    if not f:
        return ""
    low = f.lower()
    if ", con " not in low and f.count(",") < 3:
        return f
    head, _, tail = f.partition(", con ")
    if not tail:
        return f
    clausole = [c.strip().rstrip(".") for c in re.split(r";\s*|,\s*con\s*", tail) if c.strip()]
    kept: List[str] = []
    seen_sem: set[str] = set()
    for c in clausole:
        sk = _sem_key_riga(c)
        if sk in seen_sem:
            continue
        if any(_near_dup_riga(k, c) for k in kept):
            continue
        seen_sem.add(sk)
        kept.append(c)
    if not kept:
        return head.rstrip(".") + "."
    joined = _join_subordinate_clauses(kept)
    head = head.rstrip(".")
    return f"{head}, con {joined}."


def _leviga_prosa_core(text: str) -> str:
    """Dedup semantico e chiarezza; usato da compila e depura ASR."""
    if not (text or "").strip():
        return ""
    text = depura_meta_incipit_sintomi(text)
    frasi = [x.strip() for x in re.split(r"(?<=[.!?])\s+", text) if x.strip()]
    out: List[str] = []
    seen_sem: set[str] = set()
    for f in frasi:
        f = _strip_asr_inline(f)
        f = _dedup_clausole_frase(f)
        f = re.sub(r"(?i)(,\s*con\s+){2,}", ", con ", f)
        f = re.sub(r"(?i),\s*con\s+([^,]{3,}),\s*\1\b", r", con \1", f)
        sk = _sem_key_riga(f)
        if sk in seen_sem and len(frasi) > 1:
            continue
        if out and _near_dup_riga(out[-1], f):
            continue
        seen_sem.add(sk)
        out.append(f.rstrip("."))
    try:
        from core.clinical_narrative_flow import normalizza_chiarezza_motivo

        t = normalizza_chiarezza_motivo(". ".join(out) + ("." if out else ""))
    except Exception:
        t = ". ".join(out) + ("." if out else "")
    t = re.sub(r"\.\s*\.", ".", t)
    t = re.sub(r"\s+,", ",", t)
    if t and not t.endswith((".", "!", "?")):
        t += "."
    return t.strip()


def leviga_prosa_sintomi_riferiti(text: str) -> str:
    """
    Levigatura finale del Racconto del paziente: dedup semantico, niente catene
    «, con …, con …» ridondanti, frasi distinte per distretto.
    """
    if not (text or "").strip():
        return ""
    if re.search(
        r"(?i)\b("
        r"rispetto\s+alla\s+seduta\s+precedente|seduta\s+precedente|"
        r"riferisce\s+ancora|miglioramento\s+parziale\s+del\s+dolore"
        r")\b",
        text,
    ):
        return _strip_asr_inline(text).strip()
    if prosa_contiene_junk_asr(text):
        return depura_asr_prosa_sintomi(text)
    return _leviga_prosa_core(text)


def _finalizza_prosa_sintomi(text: str) -> str:
    """Pulizia finale: niente meta-riferimenti, punteggiatura coerente."""
    if not (text or "").strip():
        return ""
    t = re.sub(r"(?i)\briferisce\s+inoltre\s+", "", text or "")
    t = re.sub(r"(?i),\s*dolore\s+(?:\d+\s*[-–/]\s*\d+|\d+)\s*/\s*10", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\.\s*\.", ".", t)
    if t and not t.endswith((".", "!", "?")):
        t += "."
    return t.strip()


def _cornice_motivo_consulto(testo: str, righe: List[str]) -> str:
    """Apre con «motivo di consulto» solo se la prima voce è acuta/recente (non follow-up)."""
    s = str(testo or "").strip()
    if not s or not righe:
        return s
    try:
        from core.assessment_motivo_seduta import (
            ripulisci_abuso_motivo_consulto,
            e_prosa_prevalentemente_followup,
        )

        if e_prosa_prevalentemente_followup(s) or sum(
            1 for r in righe if "motivo di consulto" in str(r).lower()
        ) >= 2:
            return ripulisci_abuso_motivo_consulto(s) or riconcilia_cronologia_sintomi_riferiti(s)
    except Exception:
        pass
    try:
        from core.step1_longitudinale import (
            _motivo_e_acuto_o_recente,
            _RX_MOTIVO_INTENSO,
        )
    except Exception:
        return s
    capo = str(righe[0] or "")
    if re.search(
        r"(?i)\b(?:ripresent\w*|recidiv\w*|beneficio\s+dopo\s+trattamento|"
        r"inizialmente\s+efficace|trattamento\s+mirato)\b",
        s,
    ):
        return riconcilia_cronologia_sintomi_riferiti(s)
    if not (_motivo_e_acuto_o_recente(capo) or _RX_MOTIVO_INTENSO.search(capo)):
        return s
    if re.match(r"(?i)^(?:riferisce\s+)?come\s+motivo\s+di\s+consulto", s):
        return depura_meta_incipit_sintomi(s)
    body = re.sub(
        r"(?i)^(?:riferisce\s+(?:come\s+motivo\s+di\s+consulto\s+)?|"
        r"come\s+motivo\s+di\s+consulto\s+(?:riferisce\s+)?|"
        r"(?:il\s+)?paziente\s+riferisce\s+)",
        "",
        s,
    ).strip()
    if not body:
        return s
    try:
        from core.assessment_motivo_seduta import formatta_frase_motivo_consulto

        return formatta_frase_motivo_consulto(body)
    except Exception:
        if body[0].isupper():
            body = body[0].lower() + body[1:]
        return f"Come motivo di consulto riferisce {body}"


def _compatta_ripetizioni_globali(text: str) -> str:
    """Passaggio finale anti-ridondanza su prosa già composta (preserva paragrafi)."""
    if not (text or "").strip():
        return ""
    if re.search(r"\n\s*\n", text):
        blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
        return "\n\n".join(_compatta_ripetizioni_blocco(b) for b in blocks).strip()
    return _compatta_ripetizioni_blocco(text)


def _compatta_ripetizioni_blocco(text: str) -> str:
    try:
        from core.clinical_narrative_flow import normalizza_chiarezza_motivo

        t = normalizza_chiarezza_motivo(text)
    except Exception:
        t = text
    frasi = [x.strip() for x in re.split(r"(?<=[.!?])\s+", t) if x.strip()]
    out: List[str] = []
    seen: set[str] = set()
    seen_sem: set[str] = set()
    for f in frasi:
        f = _dedup_clausole_frase(f)
        k = re.sub(r"\s+", " ", f.lower())[:160]
        sk = _sem_key_riga(f)
        if k in seen or sk in seen_sem:
            continue
        if out and _near_dup_riga(out[-1], f):
            continue
        if out and k.startswith(re.sub(r"\s+", " ", out[-1].lower())[:40]):
            continue
        seen.add(k)
        seen_sem.add(sk)
        out.append(f)
    t = ". ".join(f.rstrip(".") for f in out) + ("." if out else "")
    t = re.sub(r"(?i)(riferisce inoltre\s+){2,}", "Riferisce inoltre ", t)
    t = re.sub(r"\.\s*\.", ".", t)
    t = re.sub(r"\s+,", ",", t)
    return t.strip()


def frasi_narrativa_da_integrare(narrativa: str, righe_strutturate: List[str]) -> List[str]:
    """Frasi della narrativa Step 1 non già coperte dalle righe strutturate."""
    from core.sintomi_step1_fidelity import struttura_copre_narrativa_riga

    blob = " ".join(str(x).strip() for x in (righe_strutturate or []) if str(x).strip())
    out: List[str] = []
    seen: set[str] = set()
    for chunk in re.split(r"(?<=[.!?])\s+", narrativa or ""):
        chunk = chunk.strip()
        if not chunk or len(chunk) < 12:
            continue
        if not e_solo_sintomo_riferito(chunk):
            continue
        if blob and struttura_copre_narrativa_riga(blob, chunk, overlap=0.52):
            continue
        k = re.sub(r"\s+", " ", chunk.lower())[:120]
        if k in seen:
            continue
        seen.add(k)
        out.append(chunk)
    return out


def righe_mancanti_da_narrativa(narrativa: str, righe_strutturate: List[str]) -> List[str]:
    """Alias retrocompatibile: solo frasi narrativa da integrare (non duplica righe)."""
    return frasi_narrativa_da_integrare(narrativa, righe_strutturate)
