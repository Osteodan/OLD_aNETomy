# -*- coding: utf-8 -*-
"""
Modalità di analisi **resoconto_clinico** (dettatura terapista).

Sorgente: riassunto narrativo del terapista su una seduta o su un ciclo/percorso,
non colloquio dialogico paziente né referto RM/gait strutturato né template Copia.

Profili:
  - singola_seduta — cartella della visita odierna
  - ciclo_percorso — arco temporale + stato odierno
"""
from __future__ import annotations

import re
import threading
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

RESOCONTO_CLINICO_VERSION = "resoconto_v1"

NOTA_RESOCONTO_CLINICO = (
    "Questa analisi riguarda un **resoconto clinico del terapista** "
    "(dettatura di seduta o di ciclo/percorso), non un colloquio diretto con il paziente. "
    "S, O, A e P sono ricostruiti dal riassunto: solo fatti attestati nel testo."
)

_ETICHETTA_UI = "Resoconto clinico (dettatura terapista)"
_ETICHETTE_PROFILO = {
    "singola_seduta": "Singola seduta",
    "ciclo_percorso": "Ciclo / percorso",
}


class ProfiloResocontoClinico(str, Enum):
    SINGOLA_SEDUTA = "singola_seduta"
    CICLO_PERCORSO = "ciclo_percorso"


# --- Detection ----------------------------------------------------------------

_RX_AVVIO_TERAPISTA = re.compile(
    r"(?is)^\s*(?:"
    r"oggi\s+ho\s+visitat\w*|"
    r"ho\s+visitat\w*|"
    r"la\s+paziente\s+[eè]\s+giunt\w*|"
    r"il\s+paziente\s+[eè]\s+giunt\w*|"
    r"paziente\s+[eè]\s+giunt\w*\s+in\s+visita"
    r")"
)

_RX_VOCE_TERAPISTA = re.compile(
    r"(?i)\b("
    r"oggi\s+ho\s+visitat\w*|ho\s+visitat\w*|"
    r"[eè]\s+giunt[oa]\s+in\s+visita|"
    r"viene\s+trattat\w*|viene\s+(?:poi\s+)?terminat\w*\s+il\s+trattamento|"
    r"a\s+fine\s+seduta|dopo\s+mio\s+consiglio|"
    r"attraverso\s+le\s+tecniche|presenta\s+sicuramente|"
    r"la\s+paziente\s+(?:viene|torna|andr[aà])|"
    r"il\s+paziente\s+(?:viene|torna|andr[aà])|"
    r"abbiamo\s+iniziat\w*\s+un\s+percorso|"
    r"da\s+rivedere\s+tra|"
    r"seduta\s+di\s+mantenimento"
    r")\b"
)

_RX_DIALOG_PAZIENTE = re.compile(
    r"(?i)\b("
    r"paziente\s*:\s*|terapista\s*:\s*|dottor\w*\s*:\s*|"
    r"mi\s+fa\s+male|mi\s+sento|non\s+riesco\s+a|"
    r"come\s+stai\?|dove\s+le\s+fa\s+male"
    r")\b"
)

_RX_CICLO = re.compile(
    r"(?i)\b("
    r"\d+\s*anni\s+fa|"
    r"incontri\s+totali|sedute\s+totali|"
    r"(?:quindici|quattro|cinque|sei|sette|otto|nove|dieci|\d+)\s+incontri|"
    r"una\s+volta\s+al\s+mese|cadenzat\w*|"
    r"mantenimento\s+trimestrale|mantenimento\s+mensile|"
    r"fino\s+ad?\s+oggi|"
    r"percorso\s+di\s+trattament\w*|"
    r"inizialmente\s+una\s+volta|"
    r"scal[ae]re\s+a\s+(?:due|tre|\d+)\s+mesi|"
    r"per\s+altri\s+tre\s+sedute|per\s+altri\s+\d+\s+sedute|"
    r"totale\s+di\s+\w+\s+incontri"
    r")\b"
)

# Marker di ciclo/percorso *di cura*. Esclude il bare «N anni fa», che nel corpus
# datta molto più spesso un evento APR («operato all'anca per protesi 3 anni fa»)
# che una cadenza di trattamento: usarlo per il profilo classificava le dettature
# di singola seduta come ciclo_percorso (S a due piani + Step1 in modalità
# evolutiva su una prima visita).
_RX_CICLO_PROFILO = re.compile(
    r"(?i)\b("
    r"incontri\s+totali|sedute\s+totali|"
    r"(?:quindici|quattro|cinque|sei|sette|otto|nove|dieci|\d+)\s+incontri|"
    r"una\s+volta\s+al\s+mese|cadenzat\w*|"
    r"mantenimento\s+trimestrale|mantenimento\s+mensile|"
    r"percorso\s+di\s+trattament\w*|"
    r"inizialmente\s+una\s+volta|"
    r"scal[ae]re\s+a\s+(?:due|tre|\d+)\s+mesi|"
    r"per\s+altri\s+tre\s+sedute|per\s+altri\s+\d+\s+sedute|"
    r"totale\s+di\s+\w+\s+incontri"
    r")\b"
)

_RX_OGGI_CICLO = re.compile(
    r"(?i)\b("
    r"torna\s+oggi|viene\s+oggi|oggi\s+per\s+la\s+seduta|"
    r"seduta\s+di\s+mantenimento|"
    r"si\s+presenta\s+(?:oggi\s+)?con|"
    r"penultima\s+seduta|volta\s+scorsa|"
    r"dopo\s+mio\s+consiglio\s+porta|"
    r"andr[aà]\s+nelle\s+prossime|"
    r"da\s+rivedere\s+tra"
    r")\b"
)


def sembra_resoconto_clinico(testo: str) -> bool:
    """True se narrativa terapista (seduta/ciclo), non referto RM né Copia sezionata."""
    t = str(testo or "").strip()
    if len(t) < 120:
        return False
    try:
        from core.colloquio_referto_sintomi import sembra_colloquio_referto_integrato

        if sembra_colloquio_referto_integrato(t):
            return False
    except Exception:
        pass
    try:
        from core.soap_build.copia_operatore import sembra_copia_operatore

        if sembra_copia_operatore(t):
            return False
    except Exception:
        pass

    if _RX_DIALOG_PAZIENTE.search(t) and not _RX_VOCE_TERAPISTA.search(t):
        return False

    score = 0
    if _RX_AVVIO_TERAPISTA.search(t):
        score += 2
    hits = _RX_VOCE_TERAPISTA.findall(t)
    score += min(3, len(hits))
    if _RX_CICLO.search(t):
        score += 1
    # Evita falsi positivi su colloqui lunghi con una sola frase terapista
    if score < 2:
        return False
    return True


def classifica_profilo_resoconto(
    testo: str,
    *,
    override: Optional[str] = None,
) -> ProfiloResocontoClinico:
    """Profilo singola_seduta vs ciclo_percorso (override manuale ammesso)."""
    if override in (
        ProfiloResocontoClinico.SINGOLA_SEDUTA.value,
        ProfiloResocontoClinico.CICLO_PERCORSO.value,
    ):
        return ProfiloResocontoClinico(override)
    _, profilo_tls = get_resoconto_override()
    if profilo_tls in (
        ProfiloResocontoClinico.SINGOLA_SEDUTA.value,
        ProfiloResocontoClinico.CICLO_PERCORSO.value,
    ):
        return ProfiloResocontoClinico(profilo_tls)
    t = str(testo or "")
    if _RX_CICLO_PROFILO.search(t):
        return ProfiloResocontoClinico.CICLO_PERCORSO
    return ProfiloResocontoClinico.SINGOLA_SEDUTA


def etichetta_resoconto_clinico(profilo: Optional[ProfiloResocontoClinico] = None) -> str:
    base = _ETICHETTA_UI
    if profilo is None:
        return base
    sub = _ETICHETTE_PROFILO.get(profilo.value, profilo.value)
    return f"{base} — {sub}"


def etichetta_profilo_resoconto(profilo: ProfiloResocontoClinico | str) -> str:
    key = profilo.value if isinstance(profilo, ProfiloResocontoClinico) else str(profilo)
    return _ETICHETTE_PROFILO.get(key, key)


def messaggio_nota_resoconto_clinico(
    profilo: Optional[ProfiloResocontoClinico | str] = None,
) -> str:
    msg = NOTA_RESOCONTO_CLINICO
    if profilo is not None:
        msg = f"{msg} Profilo: **{etichetta_profilo_resoconto(profilo)}**."
    return msg


def is_sorgente_resoconto_clinico(
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    testo_colloquio: Optional[str] = None,
) -> bool:
    if isinstance(step1_parsed, dict):
        if step1_parsed.get("_bootstrap_resoconto_clinico"):
            return True
        estr = step1_parsed.get("estratto_strutturato")
        if isinstance(estr, dict) and estr.get("_resoconto_clinico"):
            return True
    if testo_colloquio and sembra_resoconto_clinico(testo_colloquio):
        return True
    return False


# --- Sentence split / bucket --------------------------------------------------

_RX_O = re.compile(
    r"(?i)\b("
    r"presenta\s+(?:sicuramente|uno\s+stato)|"
    r"rigidit\w*|escursion\w*\s+articol|"
    r"test\s+di\s+valutazione|test\s+(?:sono|molto)\s+positiv|"
    r"attraverso\s+le\s+tecniche|"
    r"mobilizzazion\w*|knt\b|onde\s+d['\u2019]?urto|"
    r"ridimensionat\w*\s+le\s+attivit|"
    r"libert[aà]\s+di\s+movimento|"
    r"riduzione\s+del\s+(?:calore|gonfiore)|"
    r"rx\b|radiograf|risonanza|"
    r"deformit[aà]|displasic\w*|"
    r"trattat[oa]\s+(?:maggiormente|sia\s+con)|"
    r"articolazioni|spalle\s+e\s+i\s+gomiti|"
    r"rotazione\s+(?:interna|esterna|lombare|cervicale)|"
    # Reperti di seduta dettati dal terapista: vietati in S (voce paziente only)
    r"test\s+di\s+mobilit\w*|"
    r"all['\u2019]?osservazione|da\s+prono|da\s+supino|"
    r"alla\s+palpazione|"
    r"appaiono\s+(?:discretamente\s+)?mobili|discretamente\s+mobili|"
    r"non\s+presenta\s+(?:n[e\u00e9]\s+)?gonfiore|"
    r"sollevat[ao]\s+rispetto|ruotat[ao]\b|"
    r"limitat[ao]\s+(?:di|rispetto)"
    r")\b"
)

# Eventi APR raccontati in apertura di frase: vanno in storia clinica, non
# possono aprire `descrizione_sintomi` al posto del motivo odierno.
_RX_APR_STARTER = re.compile(
    r"(?i)^\s*(?:il\s+|la\s+)?(?:paziente\s+|signor\w*\s+)?(?:"
    r"operat[oa]\b|"
    r"intervento\b|pregress\w*\b|"
    r"un\s+incidente\b|"
    r"lesione\b|distacco\b|frattura\b|ematoma\b|"
    r"artroscopia\b|meniscectomia\b|protesi\b|asportazione\b|aspertazione\b"
    r")"
)

# Eventi remoti narrati in prosa («riferisce anche di aver avuto un trauma…»)
# → storia clinica, non motivo odierno.
_RX_APR_REMOTO = re.compile(
    r"(?i)\b("
    r"trauma\s+cranic\w*.{0,40}(?:da\s+bambino|anni\s+fa|pregress)|"
    r"aver\s+avuto\s+un\s+trauma\s+cranic|"
    r"operat[oa]\s+(?:all['\u2019]?|nel\s+|per\s+)|"
    r"asportazione\s+polipi|aspertazione\s+polipi"
    r")\b"
)

# Frammenti ASR / meta-seduta: mai in descrizione_sintomi.
_RX_S_GARBAGE = re.compile(
    r"(?i)\b("
    r"durante\s+la\s+seduta|"
    r"si\s+libera\s+nel\s+traumatici|"
    r"comunque\s+si\s+libera\b|"
    r"si\s+libera\s+nel\b"
    r")\b"
)

# Leak O tipici che non devono mai restare in Sintomi principali (dump browser/LLM).
_RX_S_CONTAMINATA = re.compile(
    r"(?i)\b("
    r"test\s+di\s+mobilit\w*|"
    r"all['\u2019]?osservazione|da\s+prono|da\s+supino|"
    r"alla\s+palpazione|"
    r"appaiono\s+(?:discretamente\s+)?mobili|discretamente\s+mobili|"
    r"rotazione\s+lombare|"
    r"spalla\s+\w+\s+sollevat|"
    r"tensione\s+occipitale|"
    r"durante\s+la\s+seduta"
    r")\b"
)

# Dettatura terapista grezza: filler ASR / 2ª persona / meta — corpus-general.
_RX_S_ASR_CRUDA = re.compile(
    r"(?i)\b("
    r"allora\s+(?:il\s+|la\s+)?paziente\s+viene|"
    r"ad\s+esempio\s+se\s+vai|"
    r"siccome\s+fa\s+un\s+per|"
    r"ha\s+(?:visto|notato)\s+che|"
    r"che\s+comunque\s+[eè]\s+quello\s+che|"
    r"dopo\s+un\s+pochin\w*|"
    r"come\s+risentimento\s+di\s+attivit"
    r")\b"
)
_RX_DISCOURSE_OPEN = re.compile(
    r"(?i)^(allora|comunque|quindi|insomma|praticamente|diciamo|beh|bene)\s+[,:]?\s*"
)
_RX_LEAD_PAZIENTE_VIENE = re.compile(
    r"(?i)^(?:il\s+|la\s+)?paziente\s+viene\s+per\b"
)
_RX_AD_ESEMPIO = re.compile(r"(?i)^ad\s+esempio\s+")
_RX_SE_VAI = re.compile(r"(?i)\bse\s+vai\s+(in|a|al|alla|alle|agli|allo)\b")
_RX_HA_VISTO_CHE = re.compile(r"(?i)^ha\s+(?:visto|notato)\s+che\s+")
_RX_SEMPRE_COMUNQUE = re.compile(r"(?i)\bsempre\s+comunque\b")
_RX_RISENTIMENTO_ATT = re.compile(
    r"(?i)(?:\s+e)?\s+come\s+risentimento\s+di\s+attivit[aà]\s+come\b"
)
_RX_FA_UN_PER = re.compile(r"(?i)\bfa\s+un\s+per\b")
# Fatto clinico recuperabile in mezzo a run-on ASR (km di corsa/camminata…).
_RX_ATT_PROF_KM = re.compile(
    r"(?i)\battivit[aà]\s+professionali\s+(\S+)\s+chilometri\s+di\s+(\w+)"
)
_RX_CHE_COMUNQUE_CRONO = re.compile(
    r"(?i)^che\s+comunque\s+[eè]\s+quello\s+che\s+"
    r"(?:ha\s+)?iniziato\s+"
    r"(da\s+(?:anni|mesi|settimane|\d+\s+\w+))\s+"
    r"a\s+dare\s+(?:fastidio|dolore)"
    r"(?:\s+e\s+anche\s+(.+))?\.?$"
)
_RX_DOLORI_SENZA_AL = re.compile(
    r"(?i)\b(dolore|fastidi[oa]?|problemi?)\s+"
    r"(ginocchio|schiena|collo|spalla|anca|gomito|polso|caviglia|"
    r"cervicale|lombare|dorsale)\b"
)
_RX_ATTIVITA_DUP = re.compile(r"(?i)\battivit[aà]\s+attivit[aà]\b")
_RX_NOME_POI_ATTIVITA_DI = re.compile(
    r"(?i)\b([a-zàèéìòù]{3,})\s+(attivit[aà]\s+di\b)"
)
_RX_INVECE_LA_SEDE = re.compile(
    r"(?i)\binvece\s+(la|il|lo|l['\u2019])\s+"
    r"(schiena|collo|ginocchio|spalla|anca|cervicale|lombare)\b"
)

_RX_P = re.compile(
    r"(?i)\b("
    r"suggerit\w*|consigli\w*|dopo\s+mio\s+consiglio|"
    r"ripet(?:e|er[aà]|erà)|prossima\s+settimana|"
    r"da\s+rivedere|aggiornarmi\s+tra|"
    r"andr[aà]\s+(?:nelle\s+prossime|a\s+fare)|"
    r"valutazione\s+chirurgic|"
    r"questionario|monitorat\w*|"
    r"impacchi|eresipela|erisipela|"
    r"salvo\s+cambi\s+di\s+programma|"
    r"nel\s+frattempo\s+verr[aà]"
    r")\b"
)

_RX_S = re.compile(
    r"(?i)\b("
    r"venut[oa]\s+per|giunt[oa].*per|arrivata\s+da\s+me\s+per|"
    r"dolore|dolori|problem\w*\s+alla|manifest\w*\s+da|"
    r"caduta|gonfiat\w*|flebit\w*|vascolar|"
    r"artrosi|impotenza\s+funzionale|"
    r"limitazione\s+funzionale|blocco\s+del\s+movimento|"
    r"vas\s*\d+|peggiorat\w*|migliorat\w*|"
    r"non\s+era\s+orientat\w*\s+al\s+trattamento|"
    r"esami\s+radiologici\s+sin\s+dall|"
    r"component\w*\s+degenerativ|"
    r"sofferenza\s+dello\s+spazio|"
    r"dolor\w*\s+della\s+volta\s+scorsa|"
    r"condizioni\s+cliniche\s+buone"
    r")\b"
)

_RX_PERCORSO = re.compile(
    r"(?i)\b("
    r"anni\s+fa|incontri|sedute|una\s+volta\s+al\s+mese|"
    r"mantenimento|cadenzat|percorso\s+di\s+tratt|"
    r"inizialmente|fino\s+ad?\s+oggi|penultima|"
    r"struttura\s+costante|assenza\s+di\s+forti\s+dolori"
    r")\b"
)


def _frasi(testo: str) -> List[str]:
    raw = str(testo or "").replace("\r\n", "\n").strip()
    if not raw:
        return []
    # A capo «morbido» (riga che non chiude la frase): è un wrap di dettatura,
    # non un confine di frase. Spezzarlo produceva frammenti troncati tipo
    # «Limitazione nell'elevazione della spalla destra rispetto alla.».
    raw = re.sub(r"(?<![.!?:;])\n(?!\n)[ \t]*", " ", raw)
    parts = re.split(r"(?<=[.!?])\s+|\n+", raw)
    out: List[str] = []
    for chunk in parts:
        s = re.sub(r"\s+", " ", chunk.strip())
        if len(s) < 15:
            continue
        if not s.endswith((".", "!", "?")):
            s = s + "."
        out.append(s)
    return out


def _is_apr_evento_remoto(frase: str) -> bool:
    """True se la frase è solo APR remoto (storia), non motivo/sintomo attuale."""
    if _RX_APR_STARTER.search(frase) and not _RX_S.search(frase):
        return True
    if _RX_APR_REMOTO.search(frase) and not re.search(
        r"(?i)\b(viene\s+per|venut[oa]\s+per|giunt[oa].*per|dolore\s+(?:al|alla|ginocchio|schiena))\b",
        frase,
    ):
        return True
    return False


def _is_s_garbage_frase(frase: str) -> bool:
    """ASR / meta-seduta: scarta da S (e da percorso)."""
    return bool(_RX_S_GARBAGE.search(frase))


def descrizione_sintomi_contaminata_resoconto(cur: str) -> bool:
    """
    True se ``descrizione_sintomi`` è un dump grezzo/browser da sostituire.

    Anti-shrink non deve conservare APR in apertura, reperti O, filler ASR
    di dettatura, né «Oggi:» mash.
    """
    t = str(cur or "").strip()
    if len(t) < 40:
        return False
    if _RX_S_CONTAMINATA.search(t) or _RX_O.search(t):
        return True
    if _RX_S_ASR_CRUDA.search(t):
        return True
    first = re.split(r"(?<=[.!?])\s+", t, maxsplit=1)[0]
    if _is_apr_evento_remoto(first if first.endswith((".", "!", "?")) else first + "."):
        return True
    if re.search(r"(?i)\bOggi:\s*", t) and (
        _RX_O.search(t) or _RX_APR_STARTER.search(t) or _RX_APR_REMOTO.search(t)
    ):
        return True
    return False


def _capitalizza_frase(s: str) -> str:
    t = str(s or "").strip()
    if not t:
        return ""
    return t[0].upper() + t[1:] if t[0].islower() else t


def _pulisci_frase_sintomi_resoconto(frase: str) -> str:
    """
    Scrub leggero corpus-general su una frase S da dettatura terapista.

    Solo filler ASR / 2ª persona / meta; non inventa fatti clinici.
    """
    t = re.sub(r"\s+", " ", str(frase or "").strip())
    if not t:
        return ""
    if _is_s_garbage_frase(t):
        return ""

    # Cronologia mash «Che comunque è quello che ha iniziato da anni…»
    m_crono = _RX_CHE_COMUNQUE_CRONO.match(t.rstrip("."))
    if m_crono:
        coda = (m_crono.group(2) or "").strip(" .")
        base = f"Presente {m_crono.group(1)}"
        if coda:
            base = f"{base} e anche {coda}"
        return _capitalizza_frase(base) + "."

    # Run-on ASR: recupera solo il fatto km/attività se presente; drop husk colloquiale.
    m_prof = _RX_ATT_PROF_KM.search(t)
    if m_prof and re.search(
        r"(?i)\b(pochin\w*|siccome|fa\s+un\s+per|gli\s+inizi\s+a\s+dar)\b",
        t,
    ):
        n_km, attiv = m_prof.group(1), m_prof.group(2)
        return (
            f"Per attività professionali percorre circa {n_km} "
            f"chilometri di {attiv}."
        )

    # Discourse openers (Allora / Comunque / …)
    t = _RX_DISCOURSE_OPEN.sub("", t)
    t = _RX_AD_ESEMPIO.sub("", t)
    t = _RX_LEAD_PAZIENTE_VIENE.sub("Viene per", t)
    t = _RX_HA_VISTO_CHE.sub("", t)

    # 2ª persona didattica in dettatura → registro clinico
    t = _RX_SE_VAI.sub(r"\1", t)
    t = _RX_SEMPRE_COMUNQUE.sub("sempre", t)
    t = _RX_RISENTIMENTO_ATT.sub(" e a", t)
    t = _RX_FA_UN_PER.sub("fa per", t)
    t = _RX_ATTIVITA_DUP.sub("attività", t)
    t = _RX_NOME_POI_ATTIVITA_DI.sub(r"\1 e \2", t)
    t = _RX_DOLORI_SENZA_AL.sub(
        lambda m: f"{m.group(1)} al {m.group(2)}"
        if m.group(1).lower() in ("dolore", "fastidio", "problema")
        or m.group(2).lower()
        in ("ginocchio", "collo", "gomito", "polso", "anca")
        else f"{m.group(1)} alla {m.group(2)}",
        t,
    )
    t = _RX_INVECE_LA_SEDE.sub(
        lambda m: (
            f"mentre sì alla {m.group(2)}"
            if m.group(1).lower() == "la"
            else f"mentre sì al {m.group(2)}"
            if m.group(1).lower() in ("il", "lo")
            else f"mentre sì {m.group(1)} {m.group(2)}"
        ),
        t,
    )

    # Residui discourse mid-frase
    t = re.sub(r"(?i)\bsiccome\s+", "", t)
    t = re.sub(r"(?i)\bdopo\s+un\s+pochin\w*\s+", "dopo poco ", t)
    t = re.sub(r"\s{2,}", " ", t)
    t = re.sub(r"\s+,", ",", t)
    t = re.sub(r",\s*,", ",", t)
    t = t.strip(" ,;:")
    if len(t) < 12:
        return ""
    # Frammenti ancora troppo colloquiali / incompleti dopo scrub
    if re.search(
        r"(?i)\b(gli\s+inizi\s+a\s+dar|un\s+per\s+attivit|se\s+vai\s+)\b",
        t,
    ):
        return ""
    if not t.endswith((".", "!", "?")):
        t = t + "."
    return _capitalizza_frase(t)


def pulisci_prosa_sintomi_resoconto(text: str) -> str:
    """
    Post-process deterministico della S da resoconto: filler ASR fuori,
    fatti clinici attestati dentro. Nessuna riscrittura LLM.
    """
    raw = str(text or "").strip()
    if not raw:
        return ""
    # Preserva eventuale prefisso «Oggi:» del profilo ciclo
    oggi_pref = ""
    m_oggi = re.match(r"(?i)^(oggi:\s*)", raw)
    if m_oggi:
        oggi_pref = "Oggi: "
        raw = raw[m_oggi.end() :].strip()

    cleaned: List[str] = []
    for fr in re.split(r"(?<=[.!?])\s+", raw):
        c = _pulisci_frase_sintomi_resoconto(fr)
        if c:
            cleaned.append(c.rstrip("."))
    if not cleaned:
        return ""
    out = ". ".join(cleaned) + "."
    out = re.sub(r"\s{2,}", " ", out).strip()
    # Solo ortografia clinica: niente depura/leviga che ri-fondono frasi.
    try:
        from core.clinical_text_orthography import normalize_clinical_italian_orthography

        out2 = normalize_clinical_italian_orthography(out)
        if out2 and len(out2) >= max(40, int(len(out) * 0.55)):
            out = out2
    except Exception:
        pass
    if oggi_pref and not re.match(r"(?i)^\s*oggi\b", out):
        out = oggi_pref + (out[0].lower() + out[1:] if out and out[0].isupper() else out)
    return out.strip()


def _bucket_frase(frase: str) -> str:
    """Ritorna 'P' | 'O' | 'S' | 'percorso' | 'drop' (priorità P > O > percorso > S)."""
    if _is_s_garbage_frase(frase):
        return "drop"
    if _RX_P.search(frase):
        return "P"
    if _RX_O.search(frase) and not (
        _RX_S.search(frase) and re.search(r"(?i)\b(venut|giunt|arrivata\s+da\s+me)\b", frase)
    ):
        # Frasi miste anamnesi+imaging storico restano S se aprono col motivo
        if re.search(r"(?i)\b(giunt|venut|arrivata\s+da\s+me|manifest\w*\s+da)\b", frase):
            return "S"
        return "O"
    if _RX_PERCORSO.search(frase) and _RX_CICLO.search(frase):
        return "percorso"
    # «Operato per asportazione polipi vescicali.» apre la frase con un evento
    # remoto e non porta sintomi attuali: storia clinica, non motivo del consulto.
    if _is_apr_evento_remoto(frase):
        return "percorso"
    if _RX_S.search(frase) or _RX_PERCORSO.search(frase):
        return "S"
    if _RX_O.search(frase):
        return "O"
    return "S"


def segmenta_resoconto_clinico(testo: str) -> Dict[str, List[str]]:
    """Spezza la narrativa in bucket S / percorso / O / P (evidence-gated)."""
    buckets: Dict[str, List[str]] = {
        "sintomi": [],
        "percorso": [],
        "obiettivo": [],
        "piano": [],
    }
    for fr in _frasi(testo):
        b = _bucket_frase(fr)
        if b == "drop":
            continue
        if b == "P":
            buckets["piano"].append(fr)
        elif b == "O":
            buckets["obiettivo"].append(fr)
        elif b == "percorso":
            buckets["percorso"].append(fr)
        else:
            buckets["sintomi"].append(fr)
    return buckets


def _prosa(lines: List[str], *, max_n: int = 12) -> str:
    kept = [re.sub(r"\s+", " ", x.strip()) for x in lines if str(x).strip()]
    return " ".join(kept[:max_n]).strip()


def _sintomi_senza_apr(lines: List[str]) -> List[str]:
    """Esclude APR remoto da qualsiasi blocco destinato a descrizione_sintomi."""
    return [fr for fr in lines if not _is_apr_evento_remoto(fr)]


def compila_descrizione_sintomi_resoconto(
    testo: str,
    *,
    profilo: Optional[ProfiloResocontoClinico] = None,
    segmenti: Optional[Dict[str, List[str]]] = None,
) -> str:
    """S da resoconto: singola = motivo/decorso; ciclo = percorso + oggi."""
    profilo = profilo or classifica_profilo_resoconto(testo)
    seg = segmenti or segmenta_resoconto_clinico(testo)
    sintomi = _sintomi_senza_apr(list(seg.get("sintomi") or []))
    # APR in «percorso» → solo storia_clinica; in S restano cadenza/cura se ciclo.
    percorso_cura = [
        fr
        for fr in (seg.get("percorso") or [])
        if not _is_apr_evento_remoto(fr)
    ]

    if profilo == ProfiloResocontoClinico.CICLO_PERCORSO:
        oggi: List[str] = []
        storia_ciclo: List[str] = []
        for fr in sintomi + percorso_cura:
            if _RX_OGGI_CICLO.search(fr) and not re.search(
                r"(?i)\b\d+\s*anni\s+fa\b", fr
            ):
                oggi.append(fr)
            else:
                storia_ciclo.append(fr)
        if not storia_ciclo and percorso_cura:
            storia_ciclo = list(percorso_cura)
        if not oggi and sintomi:
            # fallback: ultime frasi sintomi come "oggi"
            oggi = sintomi[-2:] if len(sintomi) > 2 else list(sintomi)
            storia_ciclo = sintomi[:-2] if len(sintomi) > 2 else []
        # Mai ripescare APR nel fallback
        oggi = _sintomi_senza_apr(oggi)
        storia_ciclo = _sintomi_senza_apr(storia_ciclo)
        blocchi: List[str] = []
        if storia_ciclo:
            blocchi.append(_prosa(storia_ciclo, max_n=14))
        if oggi:
            oggi_txt = _prosa(oggi, max_n=8)
            if oggi_txt:
                if not re.match(r"(?i)^\s*oggi\b", oggi_txt):
                    oggi_txt = f"Oggi: {oggi_txt}"
                blocchi.append(oggi_txt)
        raw_ciclo = "\n\n".join(b for b in blocchi if b).strip()
        # Scrub per blocco (preserva «Oggi:» e il doppio piano)
        parti = []
        for blocco in raw_ciclo.split("\n\n"):
            parti.append(pulisci_prosa_sintomi_resoconto(blocco))
        return "\n\n".join(p for p in parti if p).strip()

    # Singola seduta: solo sintomi/anamnesi (no dump O/P / APR) + scrub ASR
    return pulisci_prosa_sintomi_resoconto(_prosa(sintomi, max_n=10))


def compila_storia_clinica_resoconto(
    testo: str,
    *,
    profilo: Optional[ProfiloResocontoClinico] = None,
    segmenti: Optional[Dict[str, List[str]]] = None,
) -> str:
    """APR/storia stabile: interventi, patologie, schema percorso se ciclo."""
    profilo = profilo or classifica_profilo_resoconto(testo)
    seg = segmenti or segmenta_resoconto_clinico(testo)
    bullets: List[str] = []
    pool = list(seg.get("percorso") or []) + list(seg.get("sintomi") or [])
    for fr in pool:
        if _is_s_garbage_frase(fr) or _RX_CHE_COMUNQUE_CRONO.match(fr.rstrip(".")):
            continue
        # «da prima dell'intervento» nella cronicità del sintomo ≠ APR
        if re.search(r"(?i)\b(?:dare\s+fastidio|tende\s+a\s+gonfi)", fr) and not _RX_APR_STARTER.search(
            fr
        ):
            if not re.search(
                r"(?i)\b(protesi|meniscectom|artroscopia|operat[oa]|frattura|"
                r"trauma\s+cranic|asportazion|aspertazion)\b",
                fr,
            ):
                continue
        if re.search(
            r"(?i)\b("
            r"protesi|artrosi|chirurgic|displas|"
            r"operat[oa]|asportazion|aspertazion|meniscectom|artroscopia|"
            r"frattura|lesione|distacco|ematoma|pregress\w*|"
            r"trauma\s+cranic|trauma\b|"
            r"incontri\s+totali|una\s+volta\s+al\s+mese|"
            r"mantenimento\s+trimestrale|rx\b|risonanza|"
            r"component\w*\s+degenerativ|cuffia\s+dei\s+rotatori|"
            r"(?:intervento|protesi)\s+(?:di|al|alla|del|della|all['\u2019])"
            r")\b",
            fr,
        ):
            line = fr.rstrip(".")
            # Taglia coda O/esame attaccata all'APR in dettatura
            line = re.split(
                r"(?i),\s*(?:dove\s+effettivamente\s+risulta|"
                r"alla\s+palpazione|all['\u2019]?osservazione|"
                r"da\s+prono|da\s+supino)\b",
                line,
                maxsplit=1,
            )[0].rstrip(" ,;")
            line = _RX_DISCOURSE_OPEN.sub("", line)
            line = re.sub(
                r"(?i)^(?:riferisce\s+anche\s+di\s+aver\s+avuto\s+(?:un\s+)?"
                r"|di\s+aver\s+avuto\s+(?:un\s+)?)",
                "",
                line,
            ).strip()
            if line:
                line = line[0].upper() + line[1:] if line[0].islower() else line
            if line and line not in bullets:
                bullets.append(line)
    if profilo == ProfiloResocontoClinico.CICLO_PERCORSO and not bullets:
        for fr in seg.get("percorso") or []:
            line = fr.rstrip(".")
            if line and line not in bullets:
                bullets.append(line)
    if not bullets:
        return ""
    return "\n".join(f"- {b}." if not b.endswith(".") else f"- {b}" for b in bullets[:10])


def compila_objective_resoconto(
    testo: str,
    *,
    segmenti: Optional[Dict[str, List[str]]] = None,
) -> Dict[str, Any]:
    seg = segmenti or segmenta_resoconto_clinico(testo)
    lines = list(seg.get("obiettivo") or [])
    if not lines:
        return {}
    # Distingui limitazioni (ROM/blocco) vs segni generali
    lim: List[str] = []
    segni: List[str] = []
    for fr in lines:
        if re.search(
            r"(?i)\b(escursion|rom\b|rotazione|limitazion|blocco|rigidit|test\b|mobilizz)\w*",
            fr,
        ):
            lim.append(fr.rstrip("."))
        else:
            segni.append(fr.rstrip("."))
    out: Dict[str, Any] = {}
    if segni:
        out["segni_clinici"] = ". ".join(segni[:6]) + "."
    if lim:
        out["limitazioni_funzionali"] = "\n".join(f"- {x}." for x in lim[:8])
        out["osservazioni_esame"] = [f"{x}." if not x.endswith(".") else x for x in lim[:8]]
    elif segni:
        out["osservazioni_esame"] = [
            (f"{x}." if not x.endswith(".") else x) for x in segni[:6]
        ]
    return out


def compila_plan_resoconto(
    testo: str,
    *,
    segmenti: Optional[Dict[str, List[str]]] = None,
) -> Dict[str, Any]:
    seg = segmenti or segmenta_resoconto_clinico(testo)
    lines = list(seg.get("piano") or [])
    # Tecniche eseguite in seduta → interventi_in_seduta se citate in O/P
    interventi: List[str] = []
    for fr in (seg.get("obiettivo") or []) + lines:
        if re.search(
            r"(?i)\b(mobilizzazion|knt|onde\s+d['\u2019]?urto|tecniche|trattat[oa]\s+maggiormente)\b",
            fr,
        ):
            interventi.append(fr.rstrip("."))
    rac = [fr.rstrip(".") for fr in lines]
    out: Dict[str, Any] = {}
    if rac:
        out["raccomandazioni_immediate"] = [f"{x}." if not x.endswith(".") else x for x in rac[:10]]
    if interventi:
        out["interventi_in_seduta"] = [
            f"{x}." if not x.endswith(".") else x for x in interventi[:8]
        ]
    # Monitoraggio da frasi "da rivedere / tra N"
    for fr in lines:
        m = re.search(
            r"(?i)(?:da\s+rivedere|aggiornarmi|rivalutazion\w*)\s+(?:tra\s+)?([^.]+)",
            fr,
        )
        if m:
            out["monitoraggio"] = m.group(0).strip().rstrip(".") + "."
            break
    return out


# --- Bootstrap Step1 / SOAP builders -----------------------------------------

def bootstrap_estratto_da_resoconto_clinico(
    testo: str,
    step1_parsed: Optional[Dict[str, Any]] = None,
    *,
    profilo_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Step 1 minimo da dettatura terapista (inventario evidence-gated)."""
    work = dict(step1_parsed) if isinstance(step1_parsed, dict) else {}
    if not deve_usare_resoconto_clinico(testo, step1_parsed=work):
        return work

    ov = profilo_override or work.get("_profilo_resoconto_clinico")
    profilo = classifica_profilo_resoconto(testo, override=ov)
    seg = segmenta_resoconto_clinico(testo)

    estr = work.get("estratto_strutturato")
    if not isinstance(estr, dict):
        estr = {}
        work["estratto_strutturato"] = estr
    else:
        estr = dict(estr)
        work["estratto_strutturato"] = estr

    att = [str(x).strip() for x in (estr.get("sintomi_attuali") or []) if str(x).strip()]
    if not att:
        att = list(seg.get("sintomi") or [])[:8]
        if profilo == ProfiloResocontoClinico.CICLO_PERCORSO:
            att = (list(seg.get("percorso") or []) + att)[:10]
        if att:
            estr["sintomi_attuali"] = att

    rep = [str(x).strip() for x in (estr.get("reperti_obiettivi_terapista") or []) if str(x).strip()]
    if not rep and seg.get("obiettivo"):
        estr["reperti_obiettivi_terapista"] = list(seg["obiettivo"])[:12]

    piano = [str(x).strip() for x in (estr.get("piano_esplicito") or []) if str(x).strip()]
    if not piano and seg.get("piano"):
        estr["piano_esplicito"] = list(seg["piano"])[:10]

    storia = [str(x).strip() for x in (estr.get("anamnesi_remota") or []) if str(x).strip()]
    if not storia:
        sc = compila_storia_clinica_resoconto(testo, profilo=profilo, segmenti=seg)
        if sc:
            estr["anamnesi_remota"] = [
                ln.lstrip("- ").strip() for ln in sc.splitlines() if ln.strip()
            ]

    estr["_resoconto_clinico"] = True
    estr["_profilo_resoconto_clinico"] = profilo.value
    work["_bootstrap_resoconto_clinico"] = RESOCONTO_CLINICO_VERSION
    work["_profilo_resoconto_clinico"] = profilo.value
    work["_testo_colloquio_per_tipo"] = testo
    if not work.get("_step1_modalita"):
        work["_step1_modalita"] = (
            "evolutiva"
            if profilo == ProfiloResocontoClinico.CICLO_PERCORSO
            else "primo"
        )
    return work


def _preserve_classic_motivo_on_resoconto_persist(
    soap: Dict[str, Any],
    cur: str,
    *,
    stub: bool,
    dirty: bool,
) -> bool:
    """
    True: Motivo già prodotto dal path classico (browser_grezzo + Pipeline B /
    section polish Medical Scribe) — non sostituirlo con dump ASR da resoconto
    solo perché più lungo o per FP dirty (es. «rigidità» paziente ≠ O).

    Regressione 249: mem Motivo Medical Scribe, DB ASR mash su update-in-place.
    Dump contaminati / stub senza Motivo scribe restano sostituibili.
    """
    if not isinstance(soap, dict):
        return False
    text = str(cur or "").strip()
    if not text or len(text) < 40:
        return False
    # Absolute: pass-2 Motivo lock always wins on persist.
    if soap.get("_soap_section_polish_motivo_locked"):
        return True
    is_scribe = False
    try:
        from core.s_completezza_motor import _ds_is_medical_scribe_prosa

        is_scribe = bool(_ds_is_medical_scribe_prosa(text))
    except Exception:
        is_scribe = False
    # Classic Medical Scribe Motivo wins over length heuristic and dirty FP
    # (patient-reported «rigidità» matches RX_O but must not ASR-clobber Motivo).
    if is_scribe and (
        soap.get("_soap_pipeline_b")
        or soap.get("_soap_section_polished")
        or soap.get("_soap_browser_grezzo")
    ):
        return True
    if is_scribe:
        return True
    if stub or dirty:
        return False
    if soap.get("_soap_pipeline_b") or soap.get("_soap_section_polished"):
        return True
    return False


def build_subjective_resoconto_clinico(
    soap: Dict[str, Any],
    *,
    transcript: str,
    profilo_override: Optional[str] = None,
) -> Dict[str, Any]:
    """S deterministica da resoconto; sostituisce dump grezzo/browser contaminati."""
    if not isinstance(soap, dict):
        return soap or {}
    if not deve_usare_resoconto_clinico(transcript):
        return soap

    profilo = classifica_profilo_resoconto(transcript, override=profilo_override)
    seg = segmenta_resoconto_clinico(transcript)
    desc = compila_descrizione_sintomi_resoconto(
        transcript, profilo=profilo, segmenti=seg
    )
    storia = compila_storia_clinica_resoconto(
        transcript, profilo=profilo, segmenti=seg
    )

    out = dict(soap)
    sub = out.get("subjective")
    if not isinstance(sub, dict):
        sub = {}
    sub = dict(sub)
    cur = str(sub.get("descrizione_sintomi") or "").strip()
    # Anti-shrink: NON conservare dump grezzo/O/APR. Sostituisci se stub,
    # contaminata, o se la S resoconto è almeno ~85% della lunghezza corrente
    # — ma mai clobber Motivo Medical Scribe / polish-locked del path classico.
    stub = (not cur) or len(cur) < 40 or cur.lower() in ("nessun dato", "n/a", "-")
    dirty = descrizione_sintomi_contaminata_resoconto(cur)
    if _preserve_classic_motivo_on_resoconto_persist(
        out, cur, stub=stub, dirty=dirty
    ):
        # Motivo classico tenuto; non marcare lock operatore da rewrite resoconto.
        return out
    if desc and (stub or dirty or len(desc) >= len(cur) * 0.85):
        try:
            from core.s_prosa_lock import set_descrizione_sintomi

            out["subjective"] = sub
            set_descrizione_sintomi(
                out, desc, writer="core.resoconto_clinico", force=True
            )
            sub = out.get("subjective") if isinstance(out.get("subjective"), dict) else sub
            sub = dict(sub)
        except Exception:
            sub["descrizione_sintomi"] = desc
    if storia.strip():
        cur_st = str(sub.get("storia_clinica") or "").strip()
        if not cur_st or dirty or len(storia) >= len(cur_st) * 0.85:
            sub["storia_clinica"] = storia
    sub["sintomi_riferiti_operatore"] = True
    out["subjective"] = sub
    out["_resoconto_clinico"] = RESOCONTO_CLINICO_VERSION
    out["_profilo_resoconto_clinico"] = profilo.value
    # Lock: Pipeline B / sync / coverage non devono ripastare il grezzo su S.
    out["_soap_lock_operatore_sintomi"] = True
    out["_s_prose_locked"] = True
    return out


def build_objective_resoconto_clinico(
    soap: Dict[str, Any],
    *,
    transcript: str,
) -> Dict[str, Any]:
    if not isinstance(soap, dict):
        return soap or {}
    built = compila_objective_resoconto(transcript)
    if not built:
        return soap
    out = dict(soap)
    obj = out.get("objective")
    if not isinstance(obj, dict):
        obj = {}
    obj = dict(obj)
    if built.get("segni_clinici") and not str(obj.get("segni_clinici") or "").strip():
        obj["segni_clinici"] = built["segni_clinici"]
    if built.get("limitazioni_funzionali") and not str(
        obj.get("limitazioni_funzionali") or ""
    ).strip():
        obj["limitazioni_funzionali"] = built["limitazioni_funzionali"]
    oxe = obj.get("osservazioni_esame")
    if built.get("osservazioni_esame") and (
        not isinstance(oxe, list) or not any(str(x).strip() for x in oxe)
    ):
        obj["osservazioni_esame"] = built["osservazioni_esame"]
    out["objective"] = obj
    return out


def build_plan_resoconto_clinico(
    soap: Dict[str, Any],
    *,
    transcript: str,
) -> Dict[str, Any]:
    if not isinstance(soap, dict):
        return soap or {}
    built = compila_plan_resoconto(transcript)
    if not built:
        return soap
    out = dict(soap)
    plan = out.get("plan")
    if not isinstance(plan, dict):
        plan = {}
    plan = dict(plan)
    rac = plan.get("raccomandazioni_immediate")
    if built.get("raccomandazioni_immediate") and not (
        (isinstance(rac, list) and rac) or (isinstance(rac, str) and rac.strip())
    ):
        plan["raccomandazioni_immediate"] = built["raccomandazioni_immediate"]
    inter = plan.get("interventi_in_seduta")
    if built.get("interventi_in_seduta") and not (
        (isinstance(inter, list) and inter) or (isinstance(inter, str) and str(inter).strip())
    ):
        plan["interventi_in_seduta"] = built["interventi_in_seduta"]
    if built.get("monitoraggio") and not str(plan.get("monitoraggio") or "").strip():
        plan["monitoraggio"] = built["monitoraggio"]
    out["plan"] = plan
    return out


def istruzioni_prompt_resoconto_clinico(
    testo: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
    profilo_override: Optional[str] = None,
) -> str:
    """Blocco da iniettare nei prompt Gemini quando la sorgente è resoconto."""
    if not deve_usare_resoconto_clinico(testo, step1_parsed=step1_parsed):
        return ""
    ov = profilo_override
    if not ov:
        risolto = resolve_profilo_resoconto_from_step1(step1_parsed, testo)
        ov = risolto.value if risolto is not None else None
    profilo = classifica_profilo_resoconto(testo, override=ov)
    if profilo == ProfiloResocontoClinico.CICLO_PERCORSO:
        regole_s = (
            "- **S `descrizione_sintomi`:** due piani — (1) percorso/ciclo "
            "(onset, tappe, cadenze, eccezioni) (2) stato e motivo di **oggi**. "
            "Non collassare tutto in un solo motivo di prima visita.\n"
            "- **S `storia_clinica`:** schema di cure, interventi, patologie, imaging "
            "storico; bullet atomici.\n"
        )
    else:
        regole_s = (
            "- **S `descrizione_sintomi`:** motivo e decorso della seduta odierna "
            "ricostruiti dal resoconto (voce paziente via terapista). "
            "Niente prefisso fisso «Come motivo di consulto».\n"
            "- **S `storia_clinica`:** APR / esami / interventi citati, atomici.\n"
        )
    return f"""
**══════════════════════════════════════════════════════════════════**
**MODALITÀ INPUT: RESOCONTO CLINICO (dettatura terapista)**
**Profilo: {etichetta_profilo_resoconto(profilo)} (`{profilo.value}`)**
**══════════════════════════════════════════════════════════════════**
Il testo NON è un colloquio dialogico paziente↔terapista. È un riassunto dettato
dal terapista. Ricostruisci la **cartella clinica SOAP** fedele al testo.

{regole_s}- **O:** solo reperti/test/ROM/imaging osservati o citati come reperto di seduta.
- **A:** sintesi breve da S+O; niente diagnosi oltre al testo.
- **P:** consigli, controlli, prossima seduta, tecniche eseguite (`interventi_in_seduta`)
  solo se espliciti.
- **Vietato** inventare sintomi, lateralità, scadenze o reperti non attestati.
- Correggi ASR evidente senza cambiare il significato clinico.
"""


def resolve_profilo_resoconto_from_step1(
    step1_parsed: Optional[Dict[str, Any]],
    transcript: str = "",
) -> Optional[ProfiloResocontoClinico]:
    if isinstance(step1_parsed, dict):
        raw = step1_parsed.get("_profilo_resoconto_clinico")
        estr = step1_parsed.get("estratto_strutturato")
        if not raw and isinstance(estr, dict):
            raw = estr.get("_profilo_resoconto_clinico")
        if raw in (
            ProfiloResocontoClinico.SINGOLA_SEDUTA.value,
            ProfiloResocontoClinico.CICLO_PERCORSO.value,
        ):
            return ProfiloResocontoClinico(raw)
    # Override operatore (gate pre-analisi)
    _, profilo_ov = get_resoconto_override()
    if profilo_ov in (
        ProfiloResocontoClinico.SINGOLA_SEDUTA.value,
        ProfiloResocontoClinico.CICLO_PERCORSO.value,
    ):
        return ProfiloResocontoClinico(profilo_ov)
    if transcript and sembra_resoconto_clinico(transcript):
        return classifica_profilo_resoconto(transcript)
    return None


# --- Override operatore (gate UI → analisi) ------------------------------------

_override_tls = threading.local()

SORGENTE_AUTO = "auto"
SORGENTE_RESOCONTO = "resoconto_clinico"
SORGENTE_COLLOQUIO = "colloquio"
PROFILO_RESOCONTO_AUTO = "auto"

_SORGENTI_VALIDE = frozenset({SORGENTE_AUTO, SORGENTE_RESOCONTO, SORGENTE_COLLOQUIO})
_PROFILI_RESOCONTO_UI = frozenset(
    {
        PROFILO_RESOCONTO_AUTO,
        ProfiloResocontoClinico.SINGOLA_SEDUTA.value,
        ProfiloResocontoClinico.CICLO_PERCORSO.value,
    }
)


def set_resoconto_override(
    *,
    sorgente: Optional[str] = None,
    profilo: Optional[str] = None,
) -> None:
    """Imposta override thread-local per la durata di un'analisi."""
    s = str(sorgente or SORGENTE_AUTO).strip().lower() or SORGENTE_AUTO
    p = str(profilo or PROFILO_RESOCONTO_AUTO).strip().lower() or PROFILO_RESOCONTO_AUTO
    if s not in _SORGENTI_VALIDE:
        s = SORGENTE_AUTO
    if p not in _PROFILI_RESOCONTO_UI:
        p = PROFILO_RESOCONTO_AUTO
    _override_tls.sorgente = s
    _override_tls.profilo = p


def clear_resoconto_override() -> None:
    for attr in ("sorgente", "profilo"):
        if hasattr(_override_tls, attr):
            delattr(_override_tls, attr)


def get_resoconto_override() -> Tuple[str, str]:
    s = getattr(_override_tls, "sorgente", None) or SORGENTE_AUTO
    p = getattr(_override_tls, "profilo", None) or PROFILO_RESOCONTO_AUTO
    if s not in _SORGENTI_VALIDE:
        s = SORGENTE_AUTO
    if p not in _PROFILI_RESOCONTO_UI:
        p = PROFILO_RESOCONTO_AUTO
    return s, p


def parse_resoconto_override_da_profilo(payload: Any) -> Tuple[str, str]:
    """Legge sorgente_input / profilo_resoconto da JSON profilo colloquio."""
    if isinstance(payload, str) and payload.strip():
        try:
            import json

            payload = json.loads(payload)
        except Exception:
            payload = None
    if not isinstance(payload, dict):
        return SORGENTE_AUTO, PROFILO_RESOCONTO_AUTO
    s = str(payload.get("sorgente_input") or SORGENTE_AUTO).strip().lower()
    p = str(payload.get("profilo_resoconto") or PROFILO_RESOCONTO_AUTO).strip().lower()
    if s not in _SORGENTI_VALIDE:
        s = SORGENTE_AUTO
    if p not in _PROFILI_RESOCONTO_UI:
        p = PROFILO_RESOCONTO_AUTO
    return s, p


def applica_resoconto_override_da_profilo(payload: Any) -> Tuple[str, str]:
    """Parse + set thread-local; ritorna (sorgente, profilo)."""
    s, p = parse_resoconto_override_da_profilo(payload)
    set_resoconto_override(sorgente=s, profilo=p)
    return s, p


def merge_resoconto_override_into_step1(
    step1_parsed: Optional[Dict[str, Any]],
    *,
    profilo_payload: Any = None,
) -> Dict[str, Any]:
    """Annota step1 con force flags da override (profilo JSON o TLS)."""
    work = dict(step1_parsed) if isinstance(step1_parsed, dict) else {}
    if profilo_payload is not None:
        s, p = parse_resoconto_override_da_profilo(profilo_payload)
    else:
        s, p = get_resoconto_override()
    if s == SORGENTE_RESOCONTO:
        work["_forza_resoconto_clinico"] = True
        work.pop("_forza_non_resoconto", None)
    elif s == SORGENTE_COLLOQUIO:
        work["_forza_non_resoconto"] = True
        work.pop("_forza_resoconto_clinico", None)
    if p in (
        ProfiloResocontoClinico.SINGOLA_SEDUTA.value,
        ProfiloResocontoClinico.CICLO_PERCORSO.value,
    ):
        work["_profilo_resoconto_clinico"] = p
        estr = work.get("estratto_strutturato")
        if isinstance(estr, dict):
            estr = dict(estr)
            estr["_profilo_resoconto_clinico"] = p
            work["estratto_strutturato"] = estr
    return work


def deve_usare_resoconto_clinico(
    testo: str,
    *,
    step1_parsed: Optional[Dict[str, Any]] = None,
) -> bool:
    """True se modalità resoconto (force UI o detector), salvo force colloquio."""
    if isinstance(step1_parsed, dict) and step1_parsed.get("_forza_non_resoconto"):
        return False
    sorgente, _ = get_resoconto_override()
    if isinstance(step1_parsed, dict) and step1_parsed.get("_forza_resoconto_clinico"):
        return True
    if sorgente == SORGENTE_COLLOQUIO:
        return False
    if sorgente == SORGENTE_RESOCONTO:
        return True
    if isinstance(step1_parsed, dict) and (
        step1_parsed.get("_bootstrap_resoconto_clinico")
        or (
            isinstance(step1_parsed.get("estratto_strutturato"), dict)
            and step1_parsed["estratto_strutturato"].get("_resoconto_clinico")
        )
    ):
        return True
    return sembra_resoconto_clinico(testo)


def etichetta_sorgente_input(sorgente: str) -> str:
    return {
        SORGENTE_AUTO: "Lascia decidere al sistema",
        SORGENTE_RESOCONTO: "Resoconto / dettatura del terapista",
        SORGENTE_COLLOQUIO: "Dialogo col paziente (colloquio)",
    }.get(str(sorgente), str(sorgente))


def etichetta_profilo_resoconto_ui(profilo: str) -> str:
    return {
        PROFILO_RESOCONTO_AUTO: "Lascia decidere al sistema",
        ProfiloResocontoClinico.SINGOLA_SEDUTA.value: "Una sola seduta (visita di oggi)",
        ProfiloResocontoClinico.CICLO_PERCORSO.value: "Intero ciclo / percorso nel tempo",
    }.get(str(profilo), etichetta_profilo_resoconto(profilo))


def proponi_resoconto_da_testo(testo: str) -> Dict[str, str]:
    """Proposta UI: se detector hit → resoconto + profilo; altrimenti auto."""
    if sembra_resoconto_clinico(testo):
        return {
            "sorgente_input": SORGENTE_RESOCONTO,
            "profilo_resoconto": classifica_profilo_resoconto(testo).value,
        }
    return {
        "sorgente_input": SORGENTE_AUTO,
        "profilo_resoconto": PROFILO_RESOCONTO_AUTO,
    }
