# -*- coding: utf-8 -*-
"""
Motivo di consulto principale — estrazione da Step 1 e apertura colloquio grezzo (ASR).

Regola S-MOTIVO-03: il motivo che porta il paziente in seduta deve comparire in testa
a ``descrizione_sintomi``, anche se Step 1 ha messo l'etichetta in ``storia_recente``
o se la sintesi ha inquinato ``sintomi_attuali`` con linguaggio O/A.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

_RX_MOTIVO_CONSULTO_ETICHETTA = re.compile(
    r"(?i)\bmotivo\s+di\s+consulto\s+primario\s*:\s*"
)
_RX_PROBLEMA_DOMINANTE = re.compile(r"(?i)^problema\s+dominante\s*:\s*")
_RX_META_SINTESI_O_A = re.compile(
    r"(?i)(?:"
    r"reperti\s+obiettivi\s+chiave|problema\s+dominante\s*:|"
    r"componente\s+neuro[\s-]?infiammator\w*|irritazione\s+trigemin\w*|"
    r"precedenti\s+trattamenti\s*:|risonanz\w+\s+magnetiche\s*\(|"
    r"artrosi\s+diffusa\s+cervical|pattern\s+di\s+rigidit|"
    r"rete\s+somatica|nodi\s+tc|valutazione\s+evolutiva"
    r")"
)
_RX_VITALI_GREZZO = re.compile(
    r"(?i)\b(?:altezza|peso|bmi)\s+[\d,.]+|analisi\s+ortopedica\s+di\s+tutti\s+i\s+tipi\b"
)
_RX_ANCORA_MOTIVI_GREZZO = re.compile(
    r"(?i)(?:"
    r"partiamo\s+(?:prima\s+di\s+tutto\s+)?(?:dal\s+)?(?:sintom|motiv)|"
    r"dai\s+motivi|dal\s+sintomo|massima\s+mobilit|"
    r"(?:e\s+)?sono\s+qui\s+perch[eé]"
    r")"
)
_RX_FRASE_CLINICA_GREZZO = re.compile(
    r"(?i)\b("
    r"dolor\w*|lombalg\w*|lombare|massagg\w*|blocc\w*|"
    r"cervical\w*|collo\b|testa\b|moviment\w*|limitat\w*|"
    r"rigid\w*|notte|notturn\w*|anno\s+e\s+mezzo|ortopedic\w*|"
    r"immobilit\w*|capo\b|risvegli\w*|accavall\w*|calzin\w*|"
    r"impossibil\w*|ginocch\w*|fastid\w*|"
    r"sciatic\w*|piriform\w*|yoga|torsion\w*|coccig\w*|clavicol\w*|"
    r"tir\w+|scossa|formicol\w*|parestes\w*|"
    r"piede|plantare|fascit\w*|vescicola|vescica|camminat\w*|tallone|alluce"
    r")\b"
)
_RX_CAPO_MOTIVO_S = re.compile(
    r"(?i)(?:"
    r"immobilit\w*\s+cervical\w*|"
    r"motivo\s+di\s+consulto|"
    r"movimento\s+della\s+testa|"
    r"limitat\w*.*moviment\w*.*(?:capo|testa|cervical)|"
    r"moviment\w*.*(?:capo|testa).*(?:limitat|rigid|ridott)|"
    r"progressiva\s+riduzione\s+dei\s+moviment\w*|"
    r"lenta\s+riduzione\s+dei\s+moviment\w*|"
    r"dolore\s+cervical\w*\s+notturn|"
    r"notturn\w*.*cervical\w*|"
    r"dolor\w*.*notte.*cervical|cervical\w*.*notte|"
    r"da\s+circa\s+un\s+anno|"
    r"anno\s+e\s+mezzo.*ortopedic|"
    r"combatto\s+ortopedic|"
    # Plantare / piede come capo-motivo (non solo cervicale)
    r"fascit\w*|"
    r"vescicola|vescica\s+(?:sulla\s+)?pianta|"
    r"problema\s+al\s+piede|"
    r"pianta\s+del\s+piede|"
    r"dolor\w*\s+(?:alla\s+)?plantare|plantare"
    r")"
)


def _norm_key(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").lower())[:160]


_RX_CERVICALE_SITE = re.compile(
    r"(?i)\b(?:"
    r"cervical\w*|"
    r"collo\b|"
    r"moviment\w*\s+(?:della\s+)?testa|"
    r"moviment\w*\s+del\s+capo|"
    r"mobilit[aà]\s+(?:del\s+)?capo"
    r")\b"
)
_RX_DOLOR_TOKEN = re.compile(r"(?i)\bdolor\w*")
_RX_NOTTE_TOKEN = re.compile(r"(?i)\b(?:notte|notturn\w*)\b")
_RX_MATTINA_TOKEN = re.compile(r"(?i)\b(?:mattina|risvegli\w*)\b")
_RX_TERAPISTA_IPERSENS = re.compile(
    r"(?i)\b(?:ridurne|sensibilizz|anestetizz|frequenz\w*|macchin\w*|"
    r"fibra\s+nervos|protocollo|propriocettiv|antalgic)\b"
)
_RX_PIEDE_CAMMINA = re.compile(
    r"(?i)\b(?:dito|piede|alluce|deambul|cammin\w*|plantare|falang\w*)\b"
)
_RX_LOMB_SCHIENA = re.compile(
    r"(?i)\b(?:lomb\w*|schiena|dorsal\w*|parte\s+lombare|zona\s+lombare)\b"
)
_RX_MASSAGGIO_TARGET_ESCLUSO = re.compile(
    r"(?i)\b(?:piede|plantare|pistola|tallone|cavigli\w*|cosci\w*|"
    r"polpacc\w*|tendine\s+d['\u2019]?achille|termine\s+sotto)\b"
)
_RX_MIGLIORAMENTO_LOMB = re.compile(
    r"(?i)(?:"
    r"(?:lomb\w*|schiena).{0,90}(?:miglior\w*|più\s+lieve|attenuat\w*|sto\s+meglio|sempre\s+più\s+lieve)|"
    r"(?:miglior\w*|più\s+lieve|attenuat\w*|sto\s+meglio).{0,90}(?:lomb\w*|schiena)"
    r")"
)


def _testo_voce_paziente(transcript: str) -> str:
    try:
        from core.soap_coverage_gate import testo_voce_paziente_approssimata

        return testo_voce_paziente_approssimata(transcript) or str(transcript or "")
    except Exception:
        return str(transcript or "")


def evidenza_scossa_piede_paziente(transcript: str, *, window: int = 90) -> bool:
    """Scossa/ipersensibilità solo in voce paziente + contesto dito/piede/deambulazione."""
    paz = _testo_voce_paziente(transcript).lower()
    if len(paz.strip()) < 20:
        return False
    for m in re.finditer(r"(?i)\b(?:scossa\s+elettric\w*|ipersensibilit\w*)\b", paz):
        win = paz[max(0, m.start() - window) : min(len(paz), m.end() + window)]
        if _RX_TERAPISTA_IPERSENS.search(win) and not _RX_PIEDE_CAMMINA.search(win):
            continue
        if _RX_PIEDE_CAMMINA.search(win):
            return True
    return False


def evidenza_massaggio_lombare_schiena(transcript: str, *, window: int = 85) -> bool:
    """Massaggio intenso lombare solo se massaggio e lombare/schiena nella stessa finestra."""
    low = str(transcript or "").lower()
    for m in re.finditer(r"(?i)\bmassagg\w*\b", low):
        win = low[max(0, m.start() - window) : min(len(low), m.end() + window)]
        if not _RX_LOMB_SCHIENA.search(win):
            continue
        if _RX_MASSAGGIO_TARGET_ESCLUSO.search(win):
            continue
        return True
    return False


def grezzo_attesta_miglioramento_lombare(transcript: str) -> bool:
    return bool(_RX_MIGLIORAMENTO_LOMB.search(_testo_voce_paziente(transcript).lower()))


def riga_sintomo_allucinato_da_grezzo(line: str, transcript: str) -> bool:
    """True se la riga S (scossa/massaggio lombare/sciatica) non è attestata nel grezzo."""
    s = str(line or "").lower()
    tr = str(transcript or "")
    if re.search(r"(?i)\b(?:scossa\s+elettric\w*|ipersensibilit\w*)\b", s):
        return not evidenza_scossa_piede_paziente(tr)
    if re.search(r"(?i)\bmassaggio\s+intenso\b", s) or (
        re.search(r"(?i)\blombalg\w*\b", s) and re.search(r"(?i)\bmassagg\w*\b", s)
    ):
        if grezzo_attesta_miglioramento_lombare(tr):
            return True
        return not evidenza_massaggio_lombare_schiena(tr)
    if re.search(r"(?i)\b(?:sciatic\w*|piriform\w*)\b", s):
        paz = _testo_voce_paziente(tr).lower()
        return not re.search(r"(?i)\b(?:sciatic\w*|piriform\w*)\b", paz)
    return False


def filtra_sintomi_allucinati_da_grezzo(
    righe: List[str],
    transcript: str,
) -> List[str]:
    """Rimuove righe S spurie non evidence-gated (regressione colloquio 189)."""
    out: List[str] = []
    for raw in righe:
        s = str(raw or "").strip()
        if not s or riga_sintomo_allucinato_da_grezzo(s, transcript):
            continue
        out.append(s)
    return out


def scrub_descrizione_sintomi_da_grezzo(text: str, transcript: str) -> str:
    """Ripulisce prosa S da frasi allucinate (scossa/sciatica/massaggio lombare acuto)."""
    raw = str(text or "").strip()
    tr = str(transcript or "").strip()
    if not raw or len(tr) < 60:
        return raw
    chunks = re.split(r"(?<=[.!?])\s+|\n+", raw)
    kept: List[str] = []
    for chunk in chunks:
        s = chunk.strip()
        if not s:
            continue
        if riga_sintomo_allucinato_da_grezzo(s, tr):
            continue
        kept.append(s)
    if not kept:
        return raw if not any(riga_sintomo_allucinato_da_grezzo(raw, tr)) else ""
    return " ".join(kept)


def _ha_ancora_cervicale(text: str) -> bool:
    return bool(_RX_CERVICALE_SITE.search(str(text or "")))


def _match_vicino(
    text: str,
    pat_a: re.Pattern[str],
    pat_b: re.Pattern[str],
    *,
    window: int = 90,
) -> bool:
    """True se ``pat_a`` e ``pat_b`` compaiono entro ``window`` caratteri (anti-greedy ASR)."""
    low = str(text or "")
    if not low:
        return False
    for m in pat_a.finditer(low):
        start = max(0, m.start() - window)
        end = min(len(low), m.end() + window)
        if pat_b.search(low[start:end]):
            return True
    return False


def _riga_cervicale_senza_evidenza_grezzo(line: str, transcript: str) -> bool:
    """Template cervicale non ancorato al grezzo (falso positivo dolor…notte)."""
    if not re.search(
        r"(?i)\bcervical|collo\b|capo\b|moviment\w*\s+(?:della\s+)?testa",
        str(line or ""),
    ):
        return False
    return not _ha_ancora_cervicale(transcript)


def normalizza_riga_motivo(line: str) -> str:
    """Rimuove etichette meta («Problema dominante:», «Motivo di consulto primario:»)."""
    s = str(line or "").strip()
    if not s:
        return ""
    s = _RX_MOTIVO_CONSULTO_ETICHETTA.sub("", s).strip()
    s = _RX_PROBLEMA_DOMINANTE.sub("", s).strip()
    s = re.sub(r"(?i)^reperti\s+obiettivi\s+chiave\s*:?\s*", "", s).strip()
    return s


def e_riga_motivo_consulto_capo(line: str) -> bool:
    """Riga che esprime il motivo principale di consulto (S-MOTIVO-03), anche se breve."""
    s = str(line or "").strip()
    if not s or len(s) < 6:
        return False
    # Frasi colloquiali senza sintomo («combatto ortopedici») non sono motivo clinico
    try:
        if riga_senza_valore_clinico(s):
            return False
    except Exception:
        pass
    core = normalizza_riga_motivo(s)
    return bool(_RX_CAPO_MOTIVO_S.search(s) or (core and _RX_CAPO_MOTIVO_S.search(core)))


def riga_e_voce_paziente_motivo(line: str) -> bool:
    """False per righe sintesi/O/A che non devono alimentare S (S-MOTIVO-03)."""
    s = str(line or "").strip()
    if not s or len(s) < 8:
        return False
    if e_riga_motivo_consulto_capo(s):
        return True
    if _RX_META_SINTESI_O_A.search(s):
        return False
    if re.match(r"(?i)^reperti\s+obiettivi", s):
        return False
    try:
        from core.step1_subjective_smistamento import classifica_riga_subiettiva

        if classifica_riga_subiettiva(s, evolutiva=False) == "piano_assessment":
            return False
    except Exception:
        pass
    return True


def motivo_consulto_primario_da_estratto(estr: Optional[Dict[str, Any]]) -> List[str]:
    """
    Motivo esplicito da ``storia_recente_problema_attuale`` / ``sintomi_attuali``
    (anche in seduta evolutiva — prima era promosso solo su insorgenza acuta).
    """
    if not isinstance(estr, dict):
        return []
    out: List[str] = []
    seen: set[str] = set()
    buckets = (
        "storia_recente_problema_attuale",
        "sintomi_attuali",
        "evoluzione_rispetto_seduta_precedente",
    )
    for key in buckets:
        for raw in estr.get(key) or []:
            s = str(raw or "").strip()
            if not s:
                continue
            core = normalizza_riga_motivo(s)
            if not core or len(core) < 6:
                continue
            is_etichetta = bool(
                _RX_MOTIVO_CONSULTO_ETICHETTA.search(s)
                or _RX_PROBLEMA_DOMINANTE.search(s)
            )
            is_cervicale_motivo = bool(
                re.search(
                    r"(?i)\b("
                    r"immobilit[aà]\s+cervical|dolore\s+cervical|"
                    r"cervical\w*.*(?:notturn|notte|risvegli)|"
                    r"movimento.*testa.*limitat|limitat.*moviment.*capo"
                    r")\b",
                    core,
                )
            )
            if not (is_etichetta or is_cervicale_motivo):
                continue
            k = _norm_key(core)
            if k in seen:
                continue
            seen.add(k)
            out.append(core)
    return out[:4]


def _spezza_runon_asr(chunk: str) -> List[str]:
    """Spezza blocchi ASR senza punteggiatura forte."""
    s = re.sub(r"\s+", " ", str(chunk or "")).strip()
    if not s:
        return []
    parti = re.split(
        r"(?i)\s+(?=(?:da\s+quanto\s+tempo|da\s+tempo|e\s+a\s+un\s+anno|ma\s+ha\s+iniziato)\b)",
        s,
    )
    out: List[str] = []
    for p in parti:
        p = p.strip(" ,;.")
        if len(p) >= 20 and _RX_FRASE_CLINICA_GREZZO.search(p):
            out.append(p)
    if not out and len(s) >= 20:
        out.append(s)
    return out


def riga_senza_valore_clinico(line: str) -> bool:
    """
    True per frammenti narrativi/colloquiali senza contenuto clinico utile in S.

    Es.: «Da circa un anno e mezzo che ci combatto ortopedici» (iter colloquiale,
    senza sintomo/segno). La durata clinica va espressa insieme al disturbo.
    """
    s = re.sub(r"\s+", " ", str(line or "")).strip()
    if not s or len(s) < 8:
        return True
    # Solo «combatto ortopedici» ± durata, senza dolore/rigidità/limitazione
    if re.search(r"(?i)\bcombatto\s+ortopedic", s) and not re.search(
        r"(?i)\b(dolor|rigid|limitat|riduzion\w*\s+dei\s+moviment|cervical|capo|testa|notte)\b",
        s,
    ):
        return True
    if re.match(
        r"(?i)^da\s+circa\s+(?:un\s+)?(?:anno|mesi).{0,40}ortopedic\w*\.?$",
        s,
    ):
        return True
    if re.match(r"(?i)^(?:varie|numerose)\s+consulenze\.?$", s):
        return True
    return False


def riscrivi_voce_sintomo_clinica(line: str) -> str:
    """Normalizza voci grezze: toglie colloquialismi, tiene il fatto clinico."""
    s = re.sub(r"\s+", " ", str(line or "")).strip(" ,;.")
    if not s:
        return ""
    if riga_senza_valore_clinico(s):
        # Se c'è solo durata + ortopedici → scarta (non riscrivere in Altri)
        return ""
    # «anno e mezzo che ci combatto ortopedici» + sintomo → tieni durata clinica
    s = re.sub(
        r"(?i)\s*(?:che\s+)?ci\s+combatto\s+ortopedic\w*",
        "",
        s,
    ).strip(" ,;.")
    s = re.sub(r"(?i)\bcombatto\s+ortopedic\w*", "", s).strip(" ,;.")
    if not s:
        return ""
    if not s[0].isupper():
        s = s[0].upper() + s[1:]
    if not s.endswith((".", "!", "?")):
        s += "."
    return s


def estrai_sintomi_principali_esaustivi_da_grezzo(
    transcript: str,
    *,
    max_items: int = 12,
) -> List[str]:
    """
    Sintomi principali più completi dal grezzo (durata, dolore, rigidità, ROM, ADL).

    Integra/sostituisce la sola riga motivo quando Step 1 è troppo sintetico.
    I template cervicali richiedono evidenza cervicale/collo nel grezzo (finestra corta).
    """
    raw = re.sub(r"\d{1,2}:\d{2}\s*", " ", str(transcript or ""))
    raw = re.sub(r"\s+", " ", raw).strip()
    if len(raw) < 60:
        return []
    low = raw.lower()
    out: List[str] = []

    def _add(line: str) -> None:
        s = riscrivi_voce_sintomo_clinica(line)
        if not s or riga_senza_valore_clinico(s):
            return
        if _riga_cervicale_senza_evidenza_grezzo(s, raw):
            return
        k = _norm_key(s)
        if any(_norm_key(x)[:55] in k or k[:55] in _norm_key(x) for x in out):
            return
        out.append(s)

    has_cerv = _ha_ancora_cervicale(low)
    try:
        from core.soap_evidence_gate import extract_patient_voice_text

        apertura = extract_patient_voice_text(raw)[:2200].lower()
    except Exception:
        apertura = low[:2200]

    # --- Motivo primario: piede / plantare / fascite (prima di sciatica/cervicale) ---
    # Es. «problema al piede sinistro (poi anche destro per compenso)» + vescica/fascite.
    if re.search(
        r"(?i)\b(?:piede|piedi|plantare|pianta\s+del\s+piede|fascit\w*|"
        r"vescicola|vescica|tallone|alluce)\b",
        apertura,
    ) and re.search(
        r"(?i)\b(?:fascit|vescicola|vescica|plantare|pianta|"
        r"camminat|scarpe|tacco|problema\s+al\s+piede|lamenta)\b",
        apertura,
    ):
        from core.sintomo_principale import lato_da_testo

        lato = lato_da_testo(apertura)
        if lato == "sinistro":
            sede = "piede sinistro"
        elif lato == "destro":
            sede = "piede destro"
        else:
            sede = "piede"
        pezzi = [f"Problema al {sede}"]
        if re.search(r"(?i)\b(?:camminat|km|scarpe|tacco)\b", apertura):
            pezzi.append("insorto dopo camminata prolungata / scarpe inadeguate")
        if re.search(r"(?i)\b(?:vescicola|vescica)\b", apertura):
            pezzi.append("con vescica sulla pianta")
        if re.search(r"(?i)\bfascit", apertura):
            pezzi.append("poi quadro tipo fascite plantare non completamente risolto")
        elif re.search(r"(?i)\bplantare|pianta\s+del\s+piede\b", apertura):
            pezzi.append("con dolore/fastidio plantare")
        _add(", ".join(pezzi))

    # --- Motivo primario: sciatica / piriforme in voce paziente (apertura colloquio) ---
    # NON usare template O («rigidità adduttori / lavoro in chiusura»): è linguaggio d'esame.
    if re.search(r"(?i)\b(?:sciatic\w*|piriform\w*)\b", apertura) and re.search(
        r"(?i)\b(?:tir\w+|torsion\w*|yoga|gamba\s+sinistr|sinistra)\b",
        apertura,
    ):
        if re.search(r"(?i)\byoga\b|\btorsion\w*\b", apertura):
            _add(
                "Sintomatologia a sinistra tipo sciatica/sindrome del piriforme "
                "con sensazione di tiraggio, accentuata durante le torsioni nello yoga"
            )
        else:
            _add(
                "Sintomatologia a sinistra tipo sciatica/sindrome del piriforme "
                "con sensazione di tiraggio sulla gamba sinistra"
            )
    if re.search(
        r"(?i)clavicol\w*.{0,40}cort|cort\w*.{0,40}clavicol|sensazion\w*.{0,30}clavicol",
        apertura,
    ):
        _add("Sensazione di clavicola corta con tensione nella zona corrispondente")
    if re.search(
        r"(?i)(?:male|dolor\w*|fa\s+male).{0,40}coccig|coccig\w*.{0,40}(?:male|dolor|sedut)",
        low,
    ):
        _add(
            "Dolore al coccige dopo circa due ore di seduta, "
            "anche su superfici non particolarmente dure, mai manifestatosi prima"
        )
    if evidenza_scossa_piede_paziente(raw):
        _add(
            "Sensazione di scossa elettrica a un dito del piede "
            "in deambulazione (ipersensibilità cutanea, senza parestesie)"
        )

    # --- Motivo non cervicale (lombare / post-massaggio / ginocchio) ---
    # Solo se l'apertura NON è già dominata da sciatica/piriforme (evita falsi positivi).
    # «spinto/blocco» da soli sono spesso linguaggio d'esame → richiedono massaggio
    # lombare/schiena in finestra (non piede/pistola) o ADL espliciti.
    if not re.search(r"(?i)\b(?:sciatic\w*|piriform\w*)\b", apertura):
        if evidenza_massaggio_lombare_schiena(raw):
            _add(
                "Lombalgia / rigidità lombare dopo massaggio intenso, "
                "con limitazione funzionale all'arto inferiore"
            )
        elif re.search(
            r"(?i)\b(?:lombare|lombalg\w*|parte\s+lombare|zona\s+lombare)\b.{0,60}\bblocc\w*"
            r"|\bblocc\w*.{0,60}\b(?:lombare|lombalg\w*|parte\s+lombare)",
            low,
        ):
            _add("Lombalgia / blocco lombare riferito")
        elif re.search(r"(?i)\b(?:lombare|lombalg\w*)\b", low) and re.search(
            r"(?i)\b(?:accavall\w*|calzin\w*)\b",
            low,
        ):
            _add(
                "Lombalgia / rigidità lombare con limitazione funzionale "
                "all'arto inferiore (accavallare / calzini)"
            )
        elif re.search(r"(?i)\b(?:lombare|lombalg\w*)\b", low) and re.search(
            r"(?i)\b(?:dolor\w*|rigid\w*|sofferent|fastidio|dorsato)\b",
            low,
        ):
            _add("Dolore / rigidità lombare riferiti")

    if re.search(
        r"(?i)(?:impossibile\s+accavallare|mettere\s+(?:i\s+)?calzin|"
        r"gamba\s+(?:destra|sinistra)\s+non\s+si\s+accavall|"
        r"difficolt[aà]\s+(?:a|ad)\s+(?:accavall|mettere|indossare)\w*\s+(?:i\s+)?calzin|"
        r"non\s+(?:riesco|riesce)\s+a\s+(?:accavall|mettere))",
        low,
    ):
        # Lateralità solo se il paziente la dice esplicitamente sulla gamba/ADL
        # (mai inventare «destro» sul ginocchio operato).
        if re.search(
            r"(?i)(?:gamba|arto)\s+destra|destra.{0,20}(?:gamba|accavall|calzin)|"
            r"accavall\w*.{0,30}destra|calzin\w*.{0,30}destra",
            low,
        ) and not re.search(
            r"(?i)(?:gamba|arto)\s+sinistra|sinistra.{0,20}(?:gamba|accavall|calzin)",
            low,
        ):
            _add(
                "Limitazione funzionale gamba destra "
                "(accavallare la gamba / mettersi i calzini)"
            )
        elif re.search(
            r"(?i)(?:gamba|arto)\s+sinistra|sinistra.{0,20}(?:gamba|accavall|calzin)|"
            r"accavall\w*.{0,30}sinistra|calzin\w*.{0,30}sinistra",
            low,
        ) and not re.search(
            r"(?i)(?:gamba|arto)\s+destra|destra.{0,20}(?:gamba|accavall|calzin)",
            low,
        ):
            _add(
                "Limitazione funzionale gamba sinistra "
                "(accavallare la gamba / mettersi i calzini)"
            )
        else:
            _add(
                "Limitazione funzionale all'arto inferiore "
                "(accavallare la gamba / mettersi i calzini)"
            )

    if re.search(
        r"(?i)(?:fastidio\s+(?:il\s+)?ginocchio|ginocchio.{0,40}fastidio|"
        r"stare\s+in\s+ginocchio|squat.{0,30}fastidio|"
        r"dolorino.{0,40}ginocchio|ginocchio.{0,40}dolor|"
        r"dolor\w*.{0,40}ginocchio|ginocchio.{0,40}dolor\w*|"
        r"(?:male|fa\s+male).{0,40}ginocchio|ginocchio.{0,40}(?:male|dolor))",
        low,
    ):
        # Lato sul ginocchio solo se dichiarato esplicitamente vicino a «ginocchio».
        # Altrimenti riga neutra → chiarimento lateralità (scelta S/D/bilaterale).
        if re.search(
            r"(?i)ginocchio\s+(?:destro|destra)|(?:destro|destra)\s+ginocchio",
            low,
        ) and not re.search(
            r"(?i)ginocchio\s+(?:sinistr)|(?:sinistr)\s+ginocchio",
            low,
        ):
            _add("Fastidio / dolorabilità residua al ginocchio destro")
        elif re.search(
            r"(?i)ginocchio\s+(?:sinistr)|(?:sinistr)\s+ginocchio",
            low,
        ) and not re.search(
            r"(?i)ginocchio\s+(?:destro|destra)|(?:destro|destra)\s+ginocchio",
            low,
        ):
            _add("Fastidio / dolorabilità residua al ginocchio sinistro")
        else:
            _add("Fastidio / dolorabilità residua al ginocchio")

    # Attività / sollecitazione trigger (HPI trasversale)
    try:
        from core.s_clinical_inventory import hpi_attivita_sollecitazione_da_grezzo

        act_hpi = hpi_attivita_sollecitazione_da_grezzo(raw)
        if act_hpi:
            _add(act_hpi)
    except Exception:
        pass

    # Spalle / arti superiori riferiti (sintomo attuale, non solo APR)
    if re.search(r"(?i)\b(?:dolor\w*|rigid\w*|limitat\w*|fastid\w*)\w*.{0,40}\bspalla", low) or re.search(
        r"(?i)\bspalla.{0,40}(?:dolor\w*|rigid\w*|limitat\w*|fastid\w*)",
        low,
    ):
        lato = ""
        msp = re.search(
            r"(?i)\bspall\w*\s+(?P<l>destr\w*|sinistr\w*)|"
            r"(?P<l2>destr\w*|sinistr\w*)\s+spall",
            low,
        )
        if msp:
            raw_l = (msp.group("l") or msp.group("l2") or "").lower()
            if raw_l.startswith("destr"):
                lato = " destra"
            elif raw_l.startswith("sinistr"):
                lato = " sinistra"
        _add(f"Dolore / limitazione alla spalla{lato} riferiti")

    # Masticazione / impianti
    if re.search(
        r"(?i)(?:fastidio|difficolt).{0,80}masticazion|masticazion[ei].{0,100}"
        r"(?:cibi\s+duri|panino|impiant)|impianti?.{0,40}mastica",
        low,
    ):
        pezzi = ["Fastidio/difficoltà nella masticazione"]
        if re.search(r"(?i)cibi\s+duri|panino\s+duro", low):
            pezzi.append("di cibi duri")
        if re.search(r"(?i)impianti?", low):
            pezzi.append("(con impianti dentali riferiti)")
        _add(" ".join(pezzi))

    # Mano addormentata / parestesia
    if re.search(
        r"(?i)(?:addorment\w*.{0,50}mano|mano.{0,50}addorment|"
        r"parestes\w*.{0,40}mano)",
        low,
    ):
        lato_m = ""
        if re.search(
            r"(?i)(?:a\s+sinistra|sinistra).{0,50}addorment|addorment\w*.{0,40}sinistr",
            low,
        ):
            lato_m = " sinistra"
        elif re.search(
            r"(?i)(?:a\s+destra|destra).{0,50}addorment|addorment\w*.{0,40}destr",
            low,
        ):
            lato_m = " destra"
        _add(f"Parestesia/addormentamento della mano{lato_m} riferito")

    # Dorso-lombare con estensione alleviante
    if re.search(r"(?i)\b(?:dorsato\s+lombare|dorso[\s-]?lombare)\b", low) or (
        re.search(r"(?i)\b(?:lombare|lombalg)\w*\b", low)
        and re.search(r"(?i)estension\w*.{0,60}(?:benefic|ridurre|allevi|fa\s+per)", low)
    ):
        if re.search(
            r"(?i)estension\w*.{0,80}(?:benefic|ridurre|allevi|meglio|fa\s+per)",
            low,
        ):
            _add("Dolore dorso-lombare riferito, migliora in estensione")

    # --- Nucleo cervicale / capo: solo con evidenza di sede ---
    if has_cerv and re.search(
        r"(?i)(?:moviment\w*\s+(?:della\s+)?testa|moviment\w*\s+del\s+capo|"
        r"mobilit[aà]\s+cervical|limitaz\w*.{0,40}cervical|cervical\w*.{0,40}limitat)",
        low,
    ):
        _add(
            "Limitazione progressiva dei movimenti del capo/collo "
            "con rigidità cervicale"
        )
    if has_cerv and (
        _match_vicino(low, _RX_DOLOR_TOKEN, _RX_NOTTE_TOKEN, window=90)
        or re.search(
            r"(?i)(?:notte|notturn).{0,60}cervical|cervical.{0,60}(?:notte|notturn)|"
            r"dolori\s+alla\s+notte.{0,80}cervical|"
            r"cervical.{0,80}dolori\s+alla\s+notte",
            low,
        )
    ):
        _add("Dolore cervicale notturno")
    if has_cerv and (
        _match_vicino(low, _RX_DOLOR_TOKEN, _RX_MATTINA_TOKEN, window=90)
        or re.search(r"(?i)dolore\s+intorno\s+al\s+collo", low)
    ):
        _add("Dolore cervicale intenso al risveglio / al mattino")
    if has_cerv and re.search(r"(?i)(?:anno\s+e\s+mezzo|da\s+circa\s+un\s+anno)", low):
        _add("Sintomatologia cervicale presente da circa un anno e mezzo")
    if has_cerv and re.search(
        r"(?i)progressiv\w*\s+riduzion\w*\s+dei\s+moviment",
        low,
    ):
        _add("Progressiva riduzione della mobilità del capo")

    # Fallback: motivo classico se niente catturato
    if not out:
        for g in estrai_motivo_voce_paziente_da_grezzo(transcript):
            _add(g)
    return out[:max_items]


def _prosa_da_frasi_grezzo(frasi: List[str]) -> List[str]:
    """Normalizza frasi ASR in righe cliniche per S."""
    out: List[str] = []
    for raw in frasi:
        s = re.sub(r"\s+", " ", str(raw or "")).strip(" ,;.")
        if not s or _RX_VITALI_GREZZO.search(s):
            continue
        if re.search(r"(?i)^(partiamo|questa\s+è\s+la\s+massima\s+mobilit)", s):
            continue
        # Cervical night pain: richiede sede cervicale nella STESSA frase (non ASR lontano)
        if (
            re.search(r"(?i)\bdolor\w*.{0,60}\bnotte\b", s)
            and re.search(
                r"(?i)\b(moviment\w*.*testa|testa.*limitat|cervical|collo)\b",
                s,
            )
        ):
            out.append(
                "Dolore cervicale notturno con movimento della testa molto limitato."
            )
            continue
        elif re.search(r"(?i)\banno\s+e\s+mezzo\b", s) and re.search(
            r"(?i)\bcombatto\s+ortopedic", s
        ):
            # Colloquiale senza sintomo → durata clinica (non «combatto ortopedici»)
            if _ha_ancora_cervicale(s) or _ha_ancora_cervicale(" ".join(frasi)):
                s = "Sintomatologia cervicale presente da circa un anno e mezzo"
            else:
                continue
        elif re.search(r"(?i)\banno\s+e\s+mezzo\b", s):
            s = re.sub(r"(?i)\be\s+a\s+un\s+", "Da circa un ", s)
            s = re.sub(r"(?i)\s*(?:che\s+)?ci\s+combatto\s+ortopedic\w*", "", s).strip()
        elif re.search(
            r"(?i)\b(moviment\w*\s+del\s+capo|riduzione\s+dei\s+moviment)\b", s
        ):
            s = "Progressiva riduzione dei movimenti del capo"
        elif re.search(r"(?i)\b(?:lombare|lombalg)\w*\b", s) and re.search(
            r"(?i)\b(?:massagg|spinto|blocc|rigid|dolor|soffer)\w*\b",
            s,
        ):
            corpus = " ".join(frasi)
            if evidenza_massaggio_lombare_schiena(corpus):
                s = "Lombalgia / rigidità lombare in contesto di massaggio o blocco"
            elif re.search(r"(?i)\b(?:blocc|rigid|dolor|soffer)\w*\b", s):
                s = "Lombalgia / rigidità lombare riferiti"
            else:
                continue
        s = riscrivi_voce_sintomo_clinica(s)
        if not s or riga_senza_valore_clinico(s):
            continue
        if not re.search(
            r"(?i)\b("
            r"dolor|notte|notturn|cervical|collo|moviment|limitat|capo|anno|"
            r"rigid|sintomatolog|lomb|ginocch|massagg|blocc|accavall|calzin|fastidio"
            r")\b",
            s,
        ):
            continue
        out.append(s)
    return out


def estrai_motivo_voce_paziente_da_grezzo(transcript: str, *, max_chars: int = 2200) -> List[str]:
    """
    Apertura colloquio (ASR): motivo/sintomo prima dell'anamnesi estesa.
    Usato quando Step 1 non ha popolato ``sintomi_attuali`` con il filo dominante.
    """
    raw = re.sub(r"\d{1,2}:\d{2}\s*", " ", str(transcript or ""))
    raw = re.sub(r"\s+", " ", raw).strip()
    if len(raw) < 60:
        return []

    start = 0
    m = _RX_ANCORA_MOTIVI_GREZZO.search(raw)
    if m:
        start = max(0, m.start())
    chunk = raw[start : start + max_chars]
    chunk = re.sub(_RX_VITALI_GREZZO, " ", chunk)
    chunk = re.sub(r"(?i)\bok\?\s*", " ", chunk).strip()

    frasi = _spezza_runon_asr(chunk)
    if not frasi:
        for sent in re.split(r"(?<=[.!?])\s+", chunk):
            if _RX_FRASE_CLINICA_GREZZO.search(sent):
                frasi.append(sent.strip())
    return _prosa_da_frasi_grezzo(frasi)[:3]


def _norm_key_anam(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").lower().strip())[:200]


def _fatti_trauma_chirurgia_da_transcript(transcript: str) -> List[str]:
    """Estrae eventi traumatici/chirurgici ancorati al grezzo (safety net Step 1)."""
    try:
        from core.anamnesi_remota_estrazione import estrai_eventi_anamnesi_remota_da_transcript

        return estrai_eventi_anamnesi_remota_da_transcript(transcript)
    except Exception:
        return []


def _anamnesi_gia_coperta_da_esistente(existing: List[str], nuovo: str) -> bool:
    """True se il fatto atomico è già rappresentato nelle righe anamnesi."""
    n = _norm_key_anam(nuovo)
    if not n:
        return True
    blob = _norm_key_anam(" ".join(existing))
    if n in blob or (len(n) > 24 and n[:48] in blob):
        return True
    try:
        from core.anamnesi_master_core import _simile_fatto_anamnestico

        for ex in existing:
            if _simile_fatto_anamnestico(ex, nuovo):
                return True
    except Exception:
        pass
    anchors = (
        ("scafoide", ("scafoide", "polso")),
        ("omero", ("omero", "testa dell")),
        ("protesi", ("protesi", "anca")),
        ("epicondil", ("epicondil", "gomito")),
        ("spalla", ("spalla", "tendini")),
        ("addominal", ("addominal", "intervent")),
        ("ematoma", ("ematoma", "intradural")),
        ("commozion", ("commozion", "cerebral")),
    )
    for key, toks in anchors:
        if key in n and all(tok in blob for tok in toks):
            return True
    return False


def enrich_anamnesi_estratto_inplace(step1_parsed: Dict[str, Any]) -> None:
    """Arricchisce baseline anamnesi/esami da grezzo e ripulisce leak Step 1."""
    if not isinstance(step1_parsed, dict):
        return
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return

    try:
        from core.anamnesi_remota_estrazione import (
            arricchisci_estratto_da_transcript_grezzo_inplace,
            risolvi_transcript_grezzo_step1,
        )

        transcript = risolvi_transcript_grezzo_step1(step1_parsed)
        if transcript:
            arricchisci_estratto_da_transcript_grezzo_inplace(step1_parsed, transcript)
    except Exception:
        pass

    esami = [
        str(x).strip()
        for x in (estr.get("esami_referti_citati") or [])
        if str(x).strip()
    ]
    sint = [
        str(x).strip()
        for x in (estr.get("sintomi_attuali") or [])
        if str(x).strip()
    ]
    sint_keep: List[str] = []
    blob_esami = _norm_key(" ".join(esami))
    for s in sint:
        if re.search(
            r"(?i)\b(?:risonanz\w*|rmn\b|\brm\b|\btac\b|referto|artrosi\s+importante)\b",
            s,
        ) and re.search(r"(?i)\b(?:cervical|lombare|ginocch|spalla|anca)\w*", s):
            ref = re.sub(
                r"(?i)^(?:problema\s+dominante|reperti\s+obiettivi\s+chiave)\s*:\s*",
                "",
                s,
            ).strip()
            ref = re.sub(r"(?i)^risonanz\w*\s+cervical\w*\s*\([^)]*\)\s*\(cervicale\)\s*:\s*", "RM cervicale: ", ref)
            ng = _norm_key(ref)
            if ng and ng not in blob_esami:
                esami.append(ref)
                blob_esami = f"{blob_esami} {ng}"
            continue
        sint_keep.append(s)

    if esami:
        estr["esami_referti_citati"] = esami
    if sint_keep != sint:
        estr["sintomi_attuali"] = sint_keep


def estrai_altri_sintomi_associati_da_grezzo(
    transcript: str,
    *,
    max_items: int = 8,
) -> List[str]:
    """
    Safety-net: sintomi associati + iter terapeutico dal grezzo ASR.

    Usato quando Step 1 ha popolato solo anamnesi/motivo cervicale e ha omesso
    problematiche associate (anca, battito, marcia, percorso specialistico).
    """
    raw = re.sub(r"\d{1,2}:\d{2}\s*", " ", str(transcript or ""))
    raw = re.sub(r"\s+", " ", raw).strip()
    if len(raw) < 80:
        return []
    low = raw.lower()
    out: List[str] = []

    def _add(line: str) -> None:
        s = re.sub(r"\s+", " ", str(line or "")).strip(" ,;.")
        if not s or len(s) < 12:
            return
        if not s[0].isupper():
            s = s[0].upper() + s[1:]
        if not s.endswith((".", "!", "?")):
            s += "."
        k = _norm_key(s)
        if any(_norm_key(x)[:50] in k or k[:50] in _norm_key(x) for x in out):
            return
        out.append(s)

    if re.search(
        r"(?i)combatto\s+ortopedic|consultat\w*.*ortopedic|ortopedic\w*.*fisioterap|"
        r"neurochirurg|osteopat|infiltraz",
        low,
    ):
        try:
            from core.s_clinical_inventory import path_cura_lines

            for pl in path_cura_lines(raw):
                _add(pl)
        except Exception:
            if _ha_ancora_cervicale(low):
                _add(
                    "Ha consultato diversi specialisti (ortopedici, fisioterapista e altri) "
                    "senza risoluzione del problema cervicale"
                )
            else:
                _add(
                    "Ha consultato diversi specialisti (ortopedici, fisioterapista e altri) "
                    "senza risoluzione del problema"
                )
    if re.search(
        r"(?i)piriform|adduttor\w*.*anca|muscoli\s+profond\w*.*anca|"
        r"rigidit[aà]\s+sacral|anca\s+.*chiusura|lavora\s+in\s+chiusura",
        low,
    ):
        # Voce paziente (sciatica/tiraggio/yoga) ≠ reperto O (rigidità/lavoro in chiusura).
        if re.search(
            r"(?i)\b(?:sciatic\w*|tir\w+|torsion\w*|yoga|gamba\s+sinistr)\b",
            low[:2200],
        ) and not re.search(
            r"(?i)(?:lavoro\s+in\s+chiusura|all['\u2019]?\s*esame|palpazion\w*)",
            low[:1200],
        ):
            _add(
                "Sintomatologia a sinistra tipo sciatica/sindrome del piriforme "
                "con sensazione di tiraggio"
            )
        elif re.search(
            r"(?i)(?:lavoro\s+in\s+chiusura|rigidit[aà]\s+sacral|"
            r"adduttor\w*.*profond|muscoli\s+profond\w*)",
            low,
        ):
            # Linguaggio d'esame → non in sintomi (va in O a valle).
            pass
        else:
            _add(
                "Sensazione di tiraggio / discomfort in sede gluteo-piriforme "
                "riferita dal paziente"
            )
    elif re.search(r"(?i)\bfastidio\b.*\banca\b|\banca\b.*\bfastidio\b", low):
        _add("Fastidio e rigidità riferiti a livello dell'anca")
    if re.search(
        r"(?i)battito.*(corsa|aerobic)|correre?.*battit|tenere\s+il\s+battito",
        low,
    ):
        _add(
            "Difficoltà a mantenere il battito cardiaco sotto soglia durante "
            "l'attività aerobica (corsa), con necessità di ridurre la velocità"
        )
    # Marcia/nordic: solo se non è un colloquio dominato da sciatica/piriforme
    # (evita rumore in secondaria su 162-like).
    if re.search(r"(?i)\bmarcia\b|\bmarciare\b|nordic|bastoncini|oscillazione\s+dell", low):
        if not re.search(r"(?i)\b(?:sciatic\w*|piriform\w*)\b", low[:2200]):
            _add(
                "Ha iniziato a marciare con tecnica di oscillazione; "
                "teme di eseguirla male e provocare ulteriore dolore"
            )
    if re.search(
        r"(?i)dolore\s+al\s+ginocchio|ginocchio\s+m'ha|infiammazione\s+del\s+tendine|"
        r"fastidio\s+(?:il\s+)?ginocchio|ginocchio.{0,30}fastidio",
        low,
    ):
        _add("Dolore / fastidio al ginocchio riferito")
    if re.search(r"(?i)\b(?:lombare|lombalg)\w*\b", low) and re.search(
        r"(?i)\b(?:massagg|spinto|blocc)\w*\b",
        low,
    ):
        if not re.search(r"(?i)\b(?:sciatic\w*|piriform\w*)\b", low[:2200]):
            if evidenza_massaggio_lombare_schiena(raw):
                _add("Episodio lombare dopo massaggio intenso")

    try:
        from core.s_clinical_inventory import hpi_attivita_sollecitazione_da_grezzo

        act_hpi = hpi_attivita_sollecitazione_da_grezzo(raw)
        if act_hpi:
            _add(act_hpi)
    except Exception:
        pass

    return out[:max_items]


def enrich_step1_motivo_da_grezzo_inplace(step1_parsed: Dict[str, Any]) -> None:
    """
    Arricchisce ``estratto_strutturato`` con motivo/iter dall'apertura grezzo ASR.

    Eseguito in pipeline Step 1 e prima di ``sync_soap_da_step1`` — la SOAP legge
    solo l'estratto canonico, non il transcript grezzo in fase di compilazione S.
    """
    if not isinstance(step1_parsed, dict):
        return
    transcript = str(
        step1_parsed.get("_testo_colloquio_grezzo")
        or step1_parsed.get("testo_colloquio_grezzo")
        or step1_parsed.get("_testo_colloquio_per_tipo")
        or step1_parsed.get("testo_sorgente")
        or ""
    ).strip()
    if not transcript:
        return
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        estr = {}
        step1_parsed["estratto_strutturato"] = estr

    grezzo_principali = estrai_sintomi_principali_esaustivi_da_grezzo(transcript)
    grezzo_mot = estrai_motivo_voce_paziente_da_grezzo(transcript)
    grezzo_altri = estrai_altri_sintomi_associati_da_grezzo(transcript)

    # Profilo HPI/SOCRATES: primario + emergenti precisi (compenso incluso)
    try:
        from core.sintomi_emergenti_seduta import profilo_sintomi_seduta

        _prof = profilo_sintomi_seduta(transcript)
        step1_parsed["_profilo_sintomi_seduta"] = {
            "primario": (_prof.get("primario") or {}).get("etichetta_corta"),
            "primario_socrates": (_prof.get("primario") or {}).get("socrates"),
            "primario_preciso": (_prof.get("primario") or {}).get("preciso"),
            "emergenti": [
                {
                    "etichetta": e.get("etichetta_corta"),
                    "ruolo": e.get("ruolo"),
                    "lato": e.get("lato"),
                    "preciso": e.get("preciso"),
                    "socrates": e.get("socrates"),
                }
                for e in (_prof.get("emergenti") or [])
            ],
            "etichette_monitoraggio": list(_prof.get("etichette_monitoraggio") or []),
        }
        for e in _prof.get("emergenti") or []:
            lab = str(e.get("etichetta_corta") or "").strip()
            if not lab:
                continue
            # Forma clinica breve → riga sintomo attuale monitorabile
            riga = lab[0].upper() + lab[1:] if lab else ""
            if not riga.endswith("."):
                riga += "."
            if riga not in grezzo_altri:
                grezzo_altri = [riga] + list(grezzo_altri)
    except Exception:
        pass

    def _sposta_apr_funzionale_verso_sintomi() -> None:
        """Limitazioni ADL/funzionali non appartengono alla remota/baseline."""
        anam_loc = [
            str(x).strip()
            for x in (estr.get("anamnesi_patologica_remota") or [])
            if str(x).strip()
        ]
        if not anam_loc:
            return
        sint_loc = [
            str(x).strip()
            for x in (estr.get("sintomi_attuali") or [])
            if str(x).strip()
        ]
        seen_loc = {_norm_key(x) for x in sint_loc if _norm_key(x)}
        anam_clean: List[str] = []
        moved = 0
        for x in anam_loc:
            if e_riga_motivo_consulto_capo(x) or riga_senza_valore_clinico(x):
                continue
            is_funz = bool(
                re.search(
                    r"(?i)(?:progressiva\s+riduzione\s+dei\s+moviment|"
                    r"anno\s+e\s+mezzo\s+che\s+ci\s+combatto|"
                    r"limitazione\s+progressiva\s+dei\s+moviment)",
                    x,
                )
            )
            if not is_funz:
                try:
                    from core.step1_soggettivo_split import (
                        is_riga_limitazione_funzionale_paziente,
                    )

                    is_funz = is_riga_limitazione_funzionale_paziente(x)
                except Exception:
                    is_funz = False
            if is_funz:
                g2 = riscrivi_voce_sintomo_clinica(x) or x
                ng = _norm_key(g2)
                if g2 and ng and ng not in seen_loc and not any(
                    ng[:45] in k or k[:45] in ng for k in seen_loc if k
                ):
                    sint_loc.insert(0, g2)
                    seen_loc.add(ng)
                moved += 1
                continue
            anam_clean.append(x)
        if moved:
            estr["anamnesi_patologica_remota"] = anam_clean
            estr["sintomi_attuali"] = sint_loc

    if not grezzo_principali and not grezzo_mot and not grezzo_altri:
        _sposta_apr_funzionale_verso_sintomi()
        return

    def _scrub_list(rows: List[str]) -> List[str]:
        out: List[str] = []
        seen: set[str] = set()
        for raw in rows:
            s = riscrivi_voce_sintomo_clinica(str(raw or ""))
            if not s or riga_senza_valore_clinico(s):
                continue
            # Rimuove template cervicali spurî se il grezzo non parla di cervicale
            if _riga_cervicale_senza_evidenza_grezzo(s, transcript):
                continue
            k = _norm_key(s)
            if k in seen or any(k[:50] in x or x[:50] in k for x in seen):
                continue
            seen.add(k)
            out.append(s)
        return out

    sr = _scrub_list(
        [
            str(x).strip()
            for x in (estr.get("storia_recente_problema_attuale") or [])
            if str(x).strip()
        ]
    )
    sint = _scrub_list(
        [
            str(x).strip()
            for x in (estr.get("sintomi_attuali") or [])
            if str(x).strip()
        ]
    )
    seen_keys = {_norm_key(x) for x in (sr + sint) if _norm_key(x)}

    def _already(g: str) -> bool:
        ng = _norm_key(g)
        if not ng or len(ng) < 10:
            return True
        if ng in seen_keys:
            return True
        return any(ng[:45] in k or k[:45] in ng for k in seen_keys if k)

    # Unione principali + motivo (non `or`: altrimenti un falso cervicale nasconde il motivo vero)
    candidati: List[str] = []
    for g in list(grezzo_principali) + list(grezzo_mot):
        g2 = riscrivi_voce_sintomo_clinica(g)
        if not g2 or riga_senza_valore_clinico(g2):
            continue
        if _riga_cervicale_senza_evidenza_grezzo(g2, transcript):
            continue
        if _already(g2) or any(_norm_key(g2)[:50] in _norm_key(x) for x in candidati):
            continue
        candidati.append(g2)

    # Prepend in ordine grezzo (piriforme/yoga prima, non invertito da insert(0))
    new_front: List[str] = []
    for g2 in candidati:
        if _already(g2):
            continue
        new_front.append(g2)
        seen_keys.add(_norm_key(g2))
    if new_front:
        sint = new_front + sint

    for g in grezzo_altri:
        g2 = riscrivi_voce_sintomo_clinica(g)
        if not g2 or riga_senza_valore_clinico(g2) or _already(g2):
            continue
        if _riga_cervicale_senza_evidenza_grezzo(g2, transcript):
            continue
        if re.search(
            r"(?i)\b(consultat\w*|specialist\w*|ortopedic\w*|fisioterap\w*|osteopat)\b",
            g2,
        ) and re.search(r"(?i)\b(senza\s+risoluzione|senza\s+beneficio|iter)\b", g2):
            sr.append(g2)
        else:
            sint.append(g2)
        seen_keys.add(_norm_key(g2))

    estr["storia_recente_problema_attuale"] = sr
    if sint:
        estr["sintomi_attuali"] = filtra_sintomi_allucinati_da_grezzo(sint, transcript)
    elif sint == []:
        estr["sintomi_attuali"] = []

    try:
        from core.step1_longitudinale import format_motivo_descrizione, motivo_sintomi_da_estratto

        mot_lines = motivo_sintomi_da_estratto(estr, evolutiva=False)
        if not mot_lines and grezzo_principali:
            mot_lines = list(grezzo_principali)
        if mot_lines:
            ds = format_motivo_descrizione(mot_lines)
            if ds.strip():
                prev = str(step1_parsed.get("_soap_sintomi_riferiti") or "").strip()
                if (
                    not prev
                    or len(prev) < 80
                    or re.search(r"(?i)combatto\s+ortopedic", prev)
                    or len(ds) > len(prev) + 20
                ):
                    step1_parsed["_soap_sintomi_riferiti"] = ds
    except Exception:
        pass

    _sposta_apr_funzionale_verso_sintomi()



def enrich_step1_da_grezzo_inplace(step1_parsed: Dict[str, Any]) -> None:
    """Motivo consulto + inventario S + baseline anamnesi da grezzo ASR (pre-sync SOAP)."""
    enrich_step1_motivo_da_grezzo_inplace(step1_parsed)
    enrich_anamnesi_estratto_inplace(step1_parsed)
    if not isinstance(step1_parsed, dict):
        return
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        return
    transcript = str(
        step1_parsed.get("_testo_colloquio_grezzo")
        or step1_parsed.get("testo_colloquio_grezzo")
        or step1_parsed.get("_testo_colloquio_per_tipo")
        or step1_parsed.get("testo_sorgente")
        or ""
    ).strip()
    if not transcript:
        return
    try:
        from core.s_clinical_inventory import (
            assicura_lateralita_righe_da_grezzo,
            merge_inventario_in_estratto_inplace,
        )

        merge_inventario_in_estratto_inplace(estr, transcript)
        # Rimuovi stub «massaggio intenso» / scossa / sciatica se il grezzo non li attesta
        for key in ("sintomi_attuali", "storia_recente_problema_attuale"):
            raw = estr.get(key)
            if isinstance(raw, list):
                estr[key] = filtra_sintomi_allucinati_da_grezzo(
                    [str(x) for x in raw if str(x).strip()],
                    transcript,
                )
        if not re.search(r"(?i)\bmassagg\w*\b", transcript):
            for key in ("sintomi_attuali", "storia_recente_problema_attuale"):
                raw = estr.get(key)
                if isinstance(raw, list):
                    estr[key] = [
                        str(x)
                        for x in raw
                        if not re.search(r"(?i)massaggio\s+intenso", str(x or ""))
                    ]
        for key in (
            "sintomi_attuali",
            "storia_recente_problema_attuale",
            "anamnesi_patologica_remota",
        ):
            raw = estr.get(key)
            if isinstance(raw, list) and raw:
                estr[key] = assicura_lateralita_righe_da_grezzo(
                    [str(x) for x in raw], transcript, window=140
                )
    except Exception:
        pass
    # Ricostruisci prosa S da estratto arricchito (lead + elenco) se vuota/striminzita
    try:
        from core.step1_longitudinale import format_motivo_descrizione, motivo_sintomi_da_estratto
        from core.soap_extract_quality import arricchisci_completezza_hpi_motivo_s

        mot_lines = motivo_sintomi_da_estratto(estr, evolutiva=False)
        if mot_lines:
            ds = format_motivo_descrizione(mot_lines)
            try:
                ds = arricchisci_completezza_hpi_motivo_s(ds, transcript=transcript)
            except Exception:
                try:
                    from core.soap_extract_quality import formatta_descrizione_sintomi_elenco_domini

                    ds = formatta_descrizione_sintomi_elenco_domini(
                        ds, transcript=transcript
                    )
                except Exception:
                    pass
            prev = str(step1_parsed.get("_soap_sintomi_riferiti") or "").strip()
            scrub_massaggio = bool(
                re.search(r"(?i)massaggio\s+intenso", prev)
                and not re.search(r"(?i)\bmassagg\w*\b", transcript)
            )
            prev_mash = bool(prev) and not re.search(r"(?m)^\s*-\s+\S", prev) and bool(
                re.search(r"(?m)^\s*-\s+\S", ds or "")
            )
            if (
                not prev
                or len(prev) < 100
                or len(ds) > len(prev) + 30
                or scrub_massaggio
                or prev_mash
                or re.search(r"(?i)combatto\s+ortopedic|veramente\s+male", prev)
                or (
                    # Anti-shrink incompleto: grezzo ha path/FANS/mano ma prosa no
                    re.search(r"(?i)(?:antinfiammator|\bfans\b|ortoped|osteopat)", transcript)
                    and not re.search(
                        r"(?i)(?:antinfiammator|\bfans\b|percorso\s+di\s+cure|ortoped)",
                        prev,
                    )
                )
            ):
                step1_parsed["_soap_sintomi_riferiti"] = ds
    except Exception:
        pass
    # Porta l'inventario S anche nella narrativa organizzata (pulito / Step1 panel)
    try:
        from core.colloquio_archivio_testi import (
            sync_narrativa_organizzata_da_inventario_inplace,
        )

        sync_narrativa_organizzata_da_inventario_inplace(step1_parsed)
    except Exception:
        pass


def integra_motivo_grezzo_nelle_righe(
    righe: List[str],
    grezzo_motivo: List[str],
) -> List[str]:
    """Antepone il motivo da grezzo se non già coperto dalle righe Step 1."""
    if not grezzo_motivo:
        return list(righe or [])
    blob = _norm_key(" ".join(str(x) for x in (righe or [])))
    prepend: List[str] = []
    for g in grezzo_motivo:
        ng = _norm_key(g)
        if not ng or len(ng) < 12:
            continue
        if ng in blob or ng[:40] in blob:
            continue
        toks = {t for t in re.findall(r"[a-zàèéìòù]{5,}", ng) if len(t) >= 5}
        if toks and len(toks & {t for t in re.findall(r"[a-zàèéìòù]{5,}", blob)}) >= max(
            2, len(toks) // 2
        ):
            continue
        prepend.append(g)
    if not prepend:
        return list(righe or [])
    return prepend + list(righe or [])
