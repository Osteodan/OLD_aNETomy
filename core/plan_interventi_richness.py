# -*- coding: utf-8 -*-
"""
Qualità di ``plan.interventi_in_seduta``: evita formule tipo «valutazione mobilità/forza»
e recupera manovre/tecniche esplicite dal transcript quando il modello resta generico.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence

_RX_VALUTAZIONE_GENERICA = re.compile(
    r"(?i)^(?:"
    r"valutazione\s+(?:della|del|di|delle|dei)\s+(?:mobilit[aà]|forza|funzionalit[aà]|"
    r"coinvolgimento|sensibilit[aà]|range)|"
    r"test\s+specifici?\s+per\s+la\s+valutazione|"
    r"esame\s+(?:obiettivo|clinico|funzionale)\s+(?:della|del|di)|"
    r"controllo\s+(?:della|del|di)\s+(?:mobilit[aà]|forza)|"
    r"verifica\s+(?:della|del|di)\s+(?:mobilit[aà]|forza|sensibilit[aà])"
    r")"
)

_RX_TRATTAMENTO_VAGO = re.compile(
    r"(?i)^(?:"
    r"trattamento\s+mirato\s+(?:su(?:lla|lle)?|sul|sui|sugli)\s+(?:regione|area|zone|distrett)|"
    r"intervento\s+mirato\s+(?:su(?:lla|lle)?|sul)|"
    r"lavoro\s+(?:mirato|localizzato)\s+(?:su(?:lla|lle)?|sul|sui)"
    r")"
)

_RX_MANOVRA_TERAPISTA = re.compile(
    r"(?i)\b(?:"
    r"manipolaz\w+|mobilizzaz\w+|rilascio|rilasci\w+|decompressione|"
    r"neuromodulaz\w+|stretching|eserciz\w+|thrust|HVLA|\bMET\b|PNF|"
    r"fasciale|miofasciale|articolare\s+indiretta|articolare\s+diretta|"
    r"trattamento\s+(?:osteopatico|fisioterapico|conservativo)|"
    r"tecnic\w+\s+(?:di|per)|lavorat\w+\s+su|intervent\w+\s+su|"
    r"applicat\w+\s+(?:su|sul)|eseguit\w+\s+(?:su|sul)|"
    r"pistola\s+massaggiante|onde\s+d['\u2019]?urto|dry\s+needling|taping|"
    r"crioterapia|termoterapia|massaggio|pressione\s+ischemica|"
    r"laser|kinesi(?:terapia)?|\bKNT\b|tecar|ultrasuon\w*"
    r")\b"
)

_RX_SOLO_VALUTAZIONE = re.compile(
    r"(?i)\b(?:"
    r"valutaz\w+|test\s+di|test\s+per|prove\s+ortopedic|ROM\b|"
    r"range\s+of\s+motion|ispezione|palpazione|misuraz\w+"
    r")\b"
)

# Voce paziente / dialogo ASR — vietata in Plan (interventi_in_seduta)
_RX_VOCE_PAZIENTE = re.compile(
    r"(?i)(?:"
    r"^e\s+mi\s+hanno\b|"
    r"\bmi\s+hanno\s+(?:fatto|dato|praticato|spinto)\b|"
    r"\b(?:io\s+)?l['\u2019]?ho\s+chiesto\b|"
    r"\bquesto\s+massaggio\b|"
    r"\bpiace\s+sentire\b|"
    r"\bdiciamo\b|"
    r"\bpraticamente\b|"
    r"\b(?:ero|sono)\s+completamente\b|"
    r"\bil\s+giorno\s+(?:dopo|successivo)\b|"
    r"\bnon\s+se\s+ne\s+rende\s+conto\b|"
    r"\binvece\s+per\s+quello\s+che\s+riguarda\b|"
    r"\buna\s+certa\s+è\b|"
    r"\bsoprattutto\s+dei\s+manipolaz\b|"
    r"\bmi\s+fa\s+male\b|"
    r"\briferisce\s+che\b|"
    r"\b(?:paziente|io)\s+(?:non\s+)?(?:riesco|sentivo|ho\s+sentito)\b"
    r")"
)

_RX_ASR_SPazzatura = re.compile(
    r"(?i)(?:"
    r"^e\s+mi\s+hanno\b|"
    r"^una\s+certa\b|"
    r"\bsoprattutto\s+questo\s+soprattutto\b|"
    r"^invece\s+per\b|"
    r"\bcompletamente\s*\.?\s*$"
    r")"
)

_RX_CONSIGLIO_GENERICO = re.compile(
    r"(?i)^consigli\s+(?:sulla|sul|sulle)\s+(?:gestione\s+posturale|movimento|postura)\b"
)

_RX_REPERTO_O_IN_PIANO = re.compile(
    r"(?i)(?:"
    r"trattamento\s+del\s+sistema\s+nervoso.*normalizzazione|"
    r"normalizzazione\s+del\s+lato\s+(?:destro|sinistro)\s*\.?$|"
    r"postura\s+globale|"
    r"tono\s+muscolare\s+rachide"
    r")"
)

_RX_TERAPISTA_O_NOTA = re.compile(
    r"(?i)\b(?:"
    r"note\s+aggiuntive|operatore|terapista|osteopata|"
    r"in\s+seduta\s+(?:si\s+)?(?:esegue|applica|effettua|lavora)|"
    r"(?:ho|abbiamo)\s+(?:eseguito|applicato|praticato)|"
    r"si\s+procede\s+(?:con|a)"
    r")\b"
)

# Lingua di piano/indicazione (anche senza «il terapista»): consente recupero manovre dal grezzo
_RX_PIANO_LINGUA = re.compile(
    r"(?i)\b(?:"
    r"trattamento|trattiamo|tratteremo|facciamo|proviamo|applich\w*|esegui(?:amo|re)?|"
    r"ti\s+(?:mando|mander[oò]|consiglio|propongo)|"
    r"da\s+fare|a\s+casa|domiciliar\w*|"
    r"indica(?:to|zione)|prescriv\w*|consigliat\w*"
    r")\b"
)

# Tecniche/mezzi citabili come voce Plan compatta (classe generale di manovre)
_RX_TECNICA_COMPATTA = re.compile(
    r"(?i)\b("
    r"onde\s+d['\u2019]?urto|rilascio\s+miofasciale|mobilizzaz\w+|manipolaz\w+|"
    r"decompressione|neuromodulaz\w+|stretching(?:\s+guidato)?|"
    r"thrust|HVLA|\bMET\b|PNF|dry\s+needling|taping|"
    r"pistola\s+massaggiante|massaggio|pressione\s+ischemica|"
    r"tutore|crioterapia|termoterapia|"
    r"laser|kinesi(?:terapia)?|\bKNT\b|tecar|ultrasuon\w*"
    r")\b"
)

# Anatomia / sede tipica in note operatore (anche senza verbo di manovra).
_RX_NOTE_OP_CLINICA = re.compile(
    r"(?i)\b(?:"
    r"zampa\s+d['\u2019]?oca|borsa\s+anserina|anserina|"
    r"tendin\w*|borsit\w*|miogelos\w*|infiamm\w*|"
    r"glute\w*|trocanter\w*|lombar\w*|cervical\w*|spall\w*|ginocchi\w*|"
    r"cavigli\w*|piede|anca|coscia|gomito|polso|alluce"
    r")\b"
)

_RX_DISTRETTO_PIANO = re.compile(
    r"(?i)\b("
    r"glute\w*|trocanter\w*|lombar\w*|cervical\w*|spall\w*|ginocchi\w*|"
    r"cavigli\w*|piede|anca|coscia|clavicol\w*|sacro|coccig\w*"
    r")\b"
    r"(?:\s+(?:sinistr\w*|destr\w*|dx|sn|sx))?"
)

# Terapista nega/evita manipolazioni in questa seduta (corpus-general)
_RX_MANIPOL_NEGATA_GREZZO = re.compile(
    r"(?i)\b(?:"
    r"non\s+(?:ti\s+)?manipol\w*|"
    r"niente\s+manipolaz\w*|"
    r"nessun[ao]?\s+manipolaz\w*|"
    r"evit(?:are|iamo|o)\s+(?:le\s+)?manipolaz\w*|"
    r"senza\s+manipolaz\w*|"
    r"non\s+(?:far[oò]|faremo|facciamo|esegu\w*)\s+(?:le\s+)?manipolaz\w*|"
    r"no\s+(?:alle\s+|alla\s+)?manipolaz\w*|"
    r"esclusion\w*\s+(?:di\s+)?manipolaz\w*"
    r")\b"
)

_RX_MANIPOL_VOCE = re.compile(r"(?i)\bmanipolaz\w*\b")

_RX_MANIPOL_EVITATIVA_IN_PIANO = re.compile(
    r"(?i)\b(?:evit|esclusion|senza|non\s+(?:fare|esegu)|no\s+alle)\w*"
)


def grezzo_nega_manipolazione(trascrizione: str) -> bool:
    """True se il grezzo attesta rifiuto/evitamento di manipolazioni in seduta."""
    return bool(_RX_MANIPOL_NEGATA_GREZZO.search(str(trascrizione or "")))


def voce_manipolazione_affermativa(voce: str) -> bool:
    """True se la voce di piano propone manipolazioni (non «evitare manipolazioni»)."""
    t = str(voce or "").strip()
    if not _RX_MANIPOL_VOCE.search(t):
        return False
    if _RX_MANIPOL_EVITATIVA_IN_PIANO.search(t):
        return False
    return True


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def intervento_e_generico(voce: str) -> bool:
    """True se la riga descrive valutazione o trattamento vago, non una manovra concreta."""
    t = str(voce or "").strip()
    if not t or len(t) < 8:
        return True
    if _RX_VALUTAZIONE_GENERICA.match(t):
        return True
    if _RX_TRATTAMENTO_VAGO.match(t):
        return True
    if _RX_SOLO_VALUTAZIONE.search(t) and not _RX_MANOVRA_TERAPISTA.search(t):
        return True
    return False


def intervento_e_voce_paziente_o_dialogo(voce: str) -> bool:
    """True se la riga è narrativa del paziente o frammento di colloquio, non un intervento."""
    t = str(voce or "").strip()
    if not t:
        return True
    if _RX_VOCE_PAZIENTE.search(t):
        return True
    if _RX_ASR_SPazzatura.search(t):
        return True
    # Path-A / Pipeline B plan ASR discipline (838/841 dumps)
    try:
        from core.soap_phased_pipeline import _plan_voce_e_dialogo_asr

        if _plan_voce_e_dialogo_asr(t):
            return True
    except Exception:
        pass
    if re.search(r"(?i)^(?:io|mi|me|mio|mia)\s+", t) and _RX_MANOVRA_TERAPISTA.search(t):
        if re.search(r"(?i)\b(?:chiesto|piace|sentire|fatto|spinto)\b", t):
            return True
    return False


def intervento_e_ammissibile_in_seduta(voce: str) -> bool:
    """True solo per indicazioni/manovre terapeutiche plausibili del terapista."""
    t = str(voce or "").strip()
    if len(t) < 10:
        return False
    if intervento_e_voce_paziente_o_dialogo(t):
        return False
    if _RX_CONSIGLIO_GENERICO.match(t):
        return False
    if _RX_REPERTO_O_IN_PIANO.search(t):
        return False
    if intervento_e_generico(t):
        return False
    return True


def filtra_interventi_ammissibili(
    interventi: Sequence[str],
    *,
    trascrizione: str = "",
) -> List[str]:
    out: List[str] = []
    seen: set[str] = set()
    nega_manipol = grezzo_nega_manipolazione(trascrizione)
    for raw in interventi or []:
        t = str(raw or "").strip()
        if not intervento_e_ammissibile_in_seduta(t):
            continue
        if nega_manipol and voce_manipolazione_affermativa(t):
            continue
        k = _norm(t)[:120]
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(t)
    return out[:12]


def _spezza_frasi(testo: str) -> List[str]:
    raw = str(testo or "").strip()
    if not raw:
        return []
    parts = re.split(r"(?<=[.!?;])\s+|\n+", raw)
    out: List[str] = []
    for p in parts:
        p = re.sub(r"\s+", " ", p).strip(" -•\t")
        if len(p) >= 12:
            out.append(p)
    return out


def _estrai_blocco_note_operatore(testo: str) -> str:
    up = (testo or "").upper()
    marker = "NOTE AGGIUNTIVE DELL'OPERATORE"
    idx = up.find(marker)
    if idx < 0:
        return ""
    return (testo or "")[idx:]


def _compattate_manovre_da_frase(frase: str) -> List[str]:
    """Da frase ASR lunga → una o più voci referto brevi (tecnica ± distretto)."""
    t = str(frase or "").strip()
    if not t:
        return []
    dist_m = _RX_DISTRETTO_PIANO.search(t)
    dist = re.sub(r"\s+", " ", dist_m.group(0)).strip() if dist_m else ""
    out: List[str] = []
    seen: set[str] = set()
    for m in _RX_TECNICA_COMPATTA.finditer(t):
        tech = re.sub(r"\s+", " ", m.group(1) or "").strip()
        if not tech:
            continue
        tech = tech[0].upper() + tech[1:]
        if dist:
            s = f"{tech} ({dist})."
        elif len(tech) < 12:
            s = f"{tech} indicato in seduta."
        else:
            s = f"{tech}."
        k = _norm(s)[:120]
        if k in seen:
            continue
        seen.add(k)
        out.append(s)
    return out


_RX_FILLER_ASR_PIANO = re.compile(
    r"(?i)\b(?:"
    r"ce\s+l['\u2019]?hai|mi\s+conviene|ok\s+che|vero\s*\?|diciamo|"
    r"sia\s+per\s+questo|per\s+questo\s+sono|mi\s+fai\s+sapere|"
    r"nella\s+migliore\s+delle\s+ipotesi"
    r")\b"
)


def estrai_manovre_da_trascrizione(trascrizione: str, *, max_voci: int = 8) -> List[str]:
    """Estrae manovre dalle note operatore o da frasi di piano/manovra nel transcript."""
    if not (trascrizione or "").strip():
        return []
    note_op = _estrai_blocco_note_operatore(trascrizione)
    corpus = note_op if note_op.strip() else trascrizione
    solo_note = bool(note_op.strip())
    nega_manipol = grezzo_nega_manipolazione(trascrizione)
    viste: set[str] = set()
    out: List[str] = []
    for frase in _spezza_frasi(corpus):
        has_manovra = bool(
            _RX_MANOVRA_TERAPISTA.search(frase) or _RX_TECNICA_COMPATTA.search(frase)
        )
        # Blocco NOTE OPERATORE: anche sedi/reperti clinici digitati (zampa d'oca…),
        # non solo frasi con verbo di manovra — testo terapista ≠ inventiva AI.
        has_note_clinica = bool(solo_note and _RX_NOTE_OP_CLINICA.search(frase))
        if not has_manovra and not has_note_clinica:
            continue
        if not solo_note and not (
            _RX_TERAPISTA_O_NOTA.search(frase) or _RX_PIANO_LINGUA.search(frase)
        ):
            continue
        # Non pescare manovre da frasi di rifiuto («Non ti manipolo»)
        if _RX_MANIPOL_NEGATA_GREZZO.search(frase):
            continue
        usa_intera = (
            (
                intervento_e_ammissibile_in_seduta(frase)
                or (solo_note and has_note_clinica and not intervento_e_voce_paziente_o_dialogo(frase))
            )
            and len(frase) <= 220
            and not _RX_FILLER_ASR_PIANO.search(frase)
        )
        if usa_intera:
            s = frase.strip()
            if s and s[0].islower():
                s = s[0].upper() + s[1:]
            candidati = [s[:280]]
        else:
            candidati = _compattate_manovre_da_frase(frase)
            if not candidati and solo_note and has_note_clinica:
                s = frase.strip()
                if s and s[0].islower():
                    s = s[0].upper() + s[1:]
                candidati = [s[:280]]
        for s in candidati:
            if not s:
                continue
            if nega_manipol and voce_manipolazione_affermativa(s):
                continue
            if (
                not _RX_TECNICA_COMPATTA.search(s)
                and not intervento_e_ammissibile_in_seduta(s)
                and not (solo_note and _RX_NOTE_OP_CLINICA.search(s))
            ):
                continue
            k = _norm(s)[:160]
            if not k or k in viste:
                continue
            viste.add(k)
            out.append(s)
            if len(out) >= max_voci:
                return out
    return out


def _lista_interventi(plan: Dict[str, Any]) -> List[str]:
    raw = plan.get("interventi_in_seduta") or plan.get("raccomandazioni_immediate") or []
    if isinstance(raw, str):
        return [x.strip() for x in raw.splitlines() if x.strip()]
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    return []


def migliora_interventi_in_seduta(
    plan: Dict[str, Any],
    *,
    trascrizione: str = "",
    soap: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Se ``interventi_in_seduta`` è solo valutazione generica, integra manovre dal transcript.
    Rimuove righe puramente valutative quando esistono alternative più specifiche.
    """
    if not isinstance(plan, dict):
        return plan or {}
    interventi = filtra_interventi_ammissibili(
        _lista_interventi(plan), trascrizione=trascrizione
    )
    generici = [x for x in interventi if intervento_e_generico(x)]
    specifici = [x for x in interventi if not intervento_e_generico(x)]

    da_testo = filtra_interventi_ammissibili(
        estrai_manovre_da_trascrizione(trascrizione), trascrizione=trascrizione
    )
    if da_testo:
        keys = {_norm(x)[:120] for x in specifici}
        for m in da_testo:
            km = _norm(m)[:120]
            if km and km not in keys:
                keys.add(km)
                specifici.append(m)

    if generici and specifici:
        interventi_out = specifici[:12]
    elif specifici:
        interventi_out = specifici[:12]
    elif da_testo:
        interventi_out = da_testo[:12]
    else:
        interventi_out = []

    final = filtra_interventi_ammissibili(
        interventi_out, trascrizione=trascrizione
    )

    if final:
        plan["interventi_in_seduta"] = final
        plan["raccomandazioni_immediate"] = list(final)
    else:
        plan["interventi_in_seduta"] = []
        plan["raccomandazioni_immediate"] = []
    return plan


def interventi_sembrano_template_standard(interventi: Sequence[str]) -> bool:
    if not interventi:
        return False
    generici = sum(1 for x in interventi if intervento_e_generico(x))
    return generici >= max(1, len(interventi) - 1)
