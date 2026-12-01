# -*- coding: utf-8 -*-
"""
Smistamento righe Step 1 tra motivo (S), anamnesi remota, iter ed esami.

S-SMIST-02: default prudente (non-sintomo → skip/sposta), split run-on, filtro ASR.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

from core.step1_longitudinale import ESTRATTO_ARRAY_KEYS, _RX_PIANO_LEAK_IN_ITER

_RX_ASSESSMENT_PLAN_LEAK = re.compile(
    r"(?i)\b("
    r"evidente\s+componente|"
    r"neuro-?\s*infiammator|"
    r"stato\s+neuro|"
    r"modulazion[ei]\s+del(lo)?\s+stato|"
    r"modulazion[ei]\s+neuro|"
    r"trattamento\s+si\s+concentra|"
    r"prossimo\s+passo|"
    r"ripristino\s+della\s+mobilit|"
    r"liberazione\s+delle\s+strutture|"
    r"approccio\s+indiretto|"
    r"piano\s+terapeutico|"
    r"prosecuzione\s+del\s+piano|"
    r"rivalutazion[ei]\s+clinica|"
    r"miglioramento\s+della\s+mobilit[aà]\s+generale|"
    r"focalizzat[oa]\s+sulla|"
    r"irritazione\s+del\s+nervo\s+trigemino"
    r")\b"
)

_RX_REPERTO_IN_SOGGETTIVO = re.compile(
    r"(?i)\b("
    r"vertebre\s+trasverse\s+dolenti|"
    r"palpazion[ei]\s+.*dolenti|"
    r"in\s+seduta\b|"
    r"rilevat[oa]\s+(?:in\s+)?seduta|"
    r"valutazione\s+funzionale\s*:|"
    r"valutazione\s+funzionale\s+ha\s+evidenziato|"
    r"l['']?esame\s+obiettivo\s+ha\s+evidenziato|"
    r"\besame\s+obiettivo\s+ha\s+evidenziato|"
    r"la\s+valutazione\s+funzionale\s+ha\s+evidenziato"
    r")\b"
)

_RX_ESAMI_REFERTI = re.compile(
    r"(?i)\b("
    r"esami?\s+reumatic|"
    r"fattore\s+reumatoide|"
    r"\bpcr\b|"
    r"uricem|"
    r"emocromo|"
    r"risonanza\s+magnetica|\brmn\b|\btac\b|\brm\s|"
    r"\bRM\s+\w+|"
    r"discopatia|protrusione\s+D\d|verticalizzazione|"
    r"calcificazione\s+del\s+tendine|"
    r"ha\s+eseguito\s+"
    r")\b"
)

_RX_COMORBIDITA_ANAMNESI = re.compile(
    r"(?i)\b("
    r"aritmia|ipertensione|ipercolesterolemia|diabete|"
    r"farmaci\s+cronici|statine|cardioaspirina|metformina|ozempic|"
    r"psa\s+elevato|coronarografia|comorbidit|terapia\s+cronica|"
    r"labcopsi|labocop|ulcere\s*\)|"
    r"utilizzo\s+di\s+bite|"
    r"esercizi\s+specifici\s+\("
    r")\b"
)

_RX_PIANO_ESPLICITO = re.compile(
    r"(?i)\b("
    r"prossimi\s+passi|sedute\s+di\s+trattamento|"
    r"modulare\s+la\s+condizione|migliorare\s+la\s+mobilit"
    r")\b"
)

_RX_ASR_FRAMMENTO = re.compile(
    r"(?i)^("
    r"più\s+a\s+(?:sinistra|destra)\s+\w+\s*$|"
    r"randomici\s+e\s+non\s+mensili|"
    r"talvolta\s+in\s+concomitanza|"
    r"delle\s+(?:spalle|anche|caviglie)\s+cervicale|"
    r"\(cervicale\)\s*:\s*limitazione|"
    r"^\(cervicale\)\s*:|"
    r"^cervicale\s*$|"
    r"lombalgia\s+acuta\s+cervicale\s*$"
    r")"
)

_RX_SINTOMO_CHIARO = re.compile(
    r"(?i)\b("
    r"dolor\w*|fastid\w*|limitaz\w*|impossibil\w*|difficolt\w*|"
    r"blocc\w*|rigid\w*|parestes\w*|intorpid\w*|formicol\w*|"
    r"brux\w*|brucior\w*|cefale\w*|mal\s+di\s+testa|"
    r"indolenz\w*|addorment\w*|calore\b|"
    r"ipoestes\w*|spilli\b|formicol\w*|"
    r"serragg\w*|mandibol\w*|digrign\w*|"
    r"accavall\w*|calzin\w*|saltell\w*|squat\w*|"
    r"esacerbat\w*|alleviat\w*|peggior\w*|miglior\w*|"
    # Sensazioni / segni riferiti dal paziente (cartella sintomi completa)
    r"sensazion\w*|scossa\w*|elettric\w*|gonfior\w*|tensione\b|"
    r"sintomatolog\w*|clavicol\w*|coccig\w*|piriform\w*|sciatic\w*|"
    r"piede\b|dito\s+del\s+piede|deambulaz\w*"
    r")\b"
)

_RX_ANAM_REMOTA_OK = re.compile(
    r"(?i)\b("
    r"frattura|"
    r"incidente|"
    r"commozione|"
    r"protesi|"
    r"artroscop|"
    r"intervent[oi]|"
    r"operazion[ei]\s+al|"
    r"distacco\s+tendini|"
    r"coxartros\w*|"
    r"anca\s+destra\s+da\s+fare|"
    r"pulizia\s+artroscop|"
    r"età\s+minorenne|"
    r"scafoide|"
    r"epicondilit|"
    r"sperone|"
    r"altezza|"
    r"peso\s+\d|"
    r"tiroidectom|tiroide|carcinoma\s+tiroideo|euthyrox"
    r")\b"
)

_RX_SINTOMO_ATTUALE = re.compile(
    r"(?i)\b("
    r"dolore\s+(?:lombare|dorsale|cervical|al\s+collo|al\s+ginocchio)|"
    r"dolore\s+al\s+ginocchio|"
    r"fastidi?\s+occasional|"
    r"rigidità\s+mattutina|"
    r"limitazione\s+.*testa|"
    r"notturn"
    r")\b"
)

# Condizioni sintomatiche ASPECIFICHE (sindromi dolorose): NON sono baseline cronica.
# Anche se «croniche», restano problemi sintomatici attuali (la baseline cronica
# accoglie malattie croniche, farmaci, interventi — non le algie aspecifiche).
_RX_SINTOMO_ASPECIFICO = re.compile(
    r"(?i)\b("
    r"cervicalgi\w*|cervico-?brachialgi\w*|"
    r"lombalgi\w*|lombo-?sciatalgi\w*|lombo-?sacralgi\w*|"
    r"dorsalgi\w*|rachialgi\w*|"
    r"sciatalgi\w*|sciatica|"
    r"gonalgi\w*|coxalgi\w*|omalgi\w*|brachialgi\w*|"
    r"pubalgi\w*|talalgi\w*|metatarsalgi\w*|"
    r"cefale\w*|emicrani\w*|"
    r"mialgi\w*|artralgi\w*|nevralgi\w*"
    r")\b"
)
# Marcatori di referto/esame: una riga di imaging/referto NON va trattata come sintomo.
_RX_REFERTO_ESAME = re.compile(
    r"(?i)\b(rm\b|rmn|risonanza|tac\b|tc\b|ecograf\w*|\beco\b|lastra|radiograf\w*|\brx\b|referto|ago(?:aspirat|biops))\b"
)


def is_sintomo_aspecifico_cronico(line: str) -> bool:
    """True se la riga è una sindrome dolorosa aspecifica (es. cervicalgia/lombalgia cronica).

    Esclude le righe di referto/esame (imaging), che restano nella sezione esami.
    """
    s = (line or "").strip()
    if not s or _RX_REFERTO_ESAME.search(s):
        return False
    return bool(_RX_SINTOMO_ASPECIFICO.search(s))


_RX_MOTIVO_CONSULTO_PRIMARIO = re.compile(r"(?i)^motivo\s+di\s+consulto\s+primario\s*:\s*")
_RX_SECTION_HEADER_ONLY = re.compile(
    r"(?i)^(?:"
    r"anamnesi\s*:|"
    r"anamnesi\s+patologica\s+remota(?:\s*\(baseline\))?|"
    r"comorbidit[aà]\s+e\s+terapia(?:\s+cronica)?|"
    r"esami[/\s]*referti\s+in\s+anamnesi|"
    r"sintomi\s+riferiti"
    r")\s*:?\s*\.?\s*$"
)


def is_motivo_consulto_line(line: str) -> bool:
    """Riga etichettata o contenuto del motivo di consulto (va in sintomi riferiti)."""
    s = (line or "").strip()
    if _RX_MOTIVO_CONSULTO_PRIMARIO.match(s):
        return True
    try:
        from core.motivo_consulto_estrazione import e_riga_motivo_consulto_capo

        return e_riga_motivo_consulto_capo(s)
    except Exception:
        return False


def strip_motivo_consulto_header(line: str) -> str:
    return _RX_MOTIVO_CONSULTO_PRIMARIO.sub("", (line or "").strip()).strip()


def _strip_iter_esami_headers(line: str) -> str:
    s = (line or "").strip()
    s = re.sub(r"(?i)^iter\s+del\s+problema\s+attuale\s*:\s*", "", s).strip()
    s = re.sub(r"(?i)^esami[/\s]*referti\s+in\s+anamnesi\s*:\s*", "", s).strip()
    return s


def _is_asr_frammento(line: str) -> bool:
    s = _strip_iter_esami_headers(line)
    if not s:
        return True
    if _RX_ASR_FRAMMENTO.search(s):
        return True
    try:
        from core.anamnesi_remota_eventi import is_evento_anamnesi_remota

        if is_evento_anamnesi_remota(s):
            return False
    except Exception:
        pass
    if len(s) < 24 and not _RX_SINTOMO_CHIARO.search(s) and not _RX_SINTOMO_ASPECIFICO.search(s):
        return True
    return False


_RX_COMANDO_SEDUTA_TERAPISTA = re.compile(
    r"(?i)\b("
    r"devi\s+fare|pieghiamo|spingo|spinge|simulazione|ci\s+rivediamo|"
    r"riproviamo|facevamo\s+della\s+schiena|passiamo\s+(?:nel|alla)|"
    r"tappo\s+formicolato|siamo\s+tutte|quanto\s+tempo\s*\?|"
    r"di\s+quante\s+ore|eh\s+s[iì]\s+il\s+massimo"
    r")\b"
)


def is_riga_dump_dialogo_sintomi(line: str) -> bool:
    """
    True se la riga non è un sintomo clinico strutturato ma un dump di dialogo/ASR
    (trascrizione grezza, comandi in seduta, chiacchiere).

    Regola generale per Step 1 / S / lateralità: i dump non entrano in
    ``sintomi_attuali`` né in ``descrizione_sintomi``.
    """
    s = str(line or "").strip()
    if not s:
        return True
    # Prosa clinica multi-sintomo (pulito organizzato) NON è dump dialogo:
    # ha marcatori sintomo e nessuna battuta/comando seduta.
    if (
        _RX_SINTOMO_CHIARO.search(s)
        and not re.search(r"(?i)\[(?:paziente|terapista|struttura|medico|operatore)", s)
        and not _RX_COMANDO_SEDUTA_TERAPISTA.search(s)
        and not re.search(r"(?i)\b(?:insomma|beh\b|diciamo|eh\s*,|ok pancia|lettino)\b", s)
    ):
        # Lista sintomi separata da virgole / prosa continua da referto
        n_sint = len(_RX_SINTOMO_CHIARO.findall(s))
        if n_sint >= 1 and not re.search(r"(?i)\b(?:ha detto|mi ha detto|tu dimmi)\b", s):
            return False
    try:
        from core.anamnesi_master_core import _sembra_trascrizione_asr_o_dialogo

        if _sembra_trascrizione_asr_o_dialogo(s):
            return True
    except Exception:
        pass
    if _RX_COMANDO_SEDUTA_TERAPISTA.search(s):
        return True
    if re.search(r"(?i)\[(?:paziente|terapista|struttura|medico|operatore)", s):
        return True
    # Multi-turno / paragrafo lungo con troppe frasi = colloquio, non bullet sintomo.
    n_break = len(re.findall(r"[.?!;]", s))
    if len(s) > 220 and n_break >= 4:
        return True
    if len(s) > 160 and s.count("?") >= 2:
        return True
    return False


def filtra_righe_sintomi_no_dump(lines: List[str]) -> List[str]:
    """
    Rimuove dump dialogo/ASR; se la riga è un blocco lungo, prova ad atomizzare
    e tenere solo clausole classificate come sintomo.
    """
    out: List[str] = []
    seen: set[str] = set()

    def _push(raw: str) -> None:
        t = str(raw or "").strip()
        if not t or is_riga_dump_dialogo_sintomi(t):
            return
        if classifica_riga_subiettiva(t) != "sintomo":
            return
        k = re.sub(r"\s+", " ", t.lower())[:160]
        if k in seen:
            return
        seen.add(k)
        out.append(t)

    for line in lines or []:
        s = str(line or "").strip()
        if not s:
            continue
        if not is_riga_dump_dialogo_sintomi(s):
            _push(s)
            continue
        for atom in split_riga_per_smistamento(s, max_len=120):
            if is_riga_dump_dialogo_sintomi(atom):
                continue
            _push(atom)
    return out


def split_riga_per_smistamento(line: str, *, max_len: int = 150) -> List[str]:
    """Spezza run-on ASR/LLM in frasi classificabili singolarmente (S-SMIST-02)."""
    s = str(line or "").strip()
    if not s:
        return []
    if len(s) <= max_len and s.count(".") <= 1 and s.count(";") <= 1:
        return [s]
    parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", s) if p.strip()]
    if len(parts) <= 1:
        parts = [p.strip() for p in re.split(r";\s+", s) if p.strip()]
    out: List[str] = []
    for p in parts or [s]:
        if len(p) > max_len:
            # Liste sintomi «a, b, c» (anche minuscole) tipiche del pulito organizzato
            pezzi = [
                x.strip()
                for x in re.split(
                    r",\s+(?=(?:"
                    r"dolor|sensazion|scossa|gonfior|fastid|rigid|limitat|"
                    r"tiragg|bruciore|parestes|clavicol|coccig|piede|gamba|"
                    r"anche\b|inoltre|mentre"
                    r"))",
                    p,
                    flags=re.I,
                )
                if x.strip()
            ]
            if len(pezzi) >= 2:
                out.extend(pezzi)
            else:
                pezzi2 = [
                    x.strip()
                    for x in re.split(r",\s+(?=[A-ZÀÈÉÌÒÙ])", p)
                    if x.strip()
                ]
                out.extend(pezzi2 if len(pezzi2) >= 2 else [p])
        else:
            out.append(p)
    return out or [s]


def classifica_riga_subiettiva(line: str, *, evolutiva: bool = False) -> str:
    """
    Ritorna: sintomo | anamnesi_remota | iter | esami | piano_assessment | skip

    S-SMIST-02: default prudente — solo marcatori chiari → sintomo.
    """
    s = _strip_iter_esami_headers(line)
    if not s:
        return "skip"
    if _RX_SECTION_HEADER_ONLY.match(s):
        return "skip"
    if is_riga_dump_dialogo_sintomi(s):
        return "skip"
    if re.search(r"(?i)\bdistretti\s+attivi\s*:", s):
        return "skip"
    if is_motivo_consulto_line(line) or re.search(
        r"(?i)\bmotivo\s+di\s+consulto\s+primario\b", s
    ):
        return "sintomo"
    if _is_asr_frammento(s):
        return "skip"
    if re.search(r"(?i)\besercizi\s+specifici\b", s) and not _RX_SINTOMO_CHIARO.search(s):
        return "skip"
    if (
        _RX_PIANO_LEAK_IN_ITER.search(s)
        or _RX_ASSESSMENT_PLAN_LEAK.search(s)
        or _RX_PIANO_ESPLICITO.search(s)
    ):
        return "piano_assessment"
    try:
        from core.subjective_esami_gate import riga_sembrava_referto_esame

        if riga_sembrava_referto_esame(s):
            return "esami"
    except Exception:
        if _RX_ESAMI_REFERTI.search(s):
            return "esami"
    if _RX_REPERTO_IN_SOGGETTIVO.search(s):
        return "piano_assessment"
    if _RX_COMORBIDITA_ANAMNESI.search(s) and not _RX_SINTOMO_CHIARO.search(s):
        return "anamnesi_remota"
    if re.search(r"(?i)\bprecedent[ei]\s+episod\w*\b", s):
        return "anamnesi_remota"
    if re.search(
        r"(?i)\b(tiroidectom|tiroide\b|carcinoma\s+tiroideo|euthyrox)\b", s
    ) and not _RX_SINTOMO_CHIARO.search(s):
        return "anamnesi_remota"
    if s.count("(") < s.count(")") and re.search(r"(?<!\()\w{2,}\)", s):
        return "anamnesi_remota"
    if re.match(r"(?i)^iter\s+del\s+problema", s):
        return "iter"
    if is_sintomo_aspecifico_cronico(s):
        return "sintomo"
    if re.search(r"(?i)\bda\s+\d+[,.]?\d*\s+anni\b", s):
        return "iter"
    try:
        from core.anamnesi_remota_eventi import is_evento_anamnesi_remota

        if is_evento_anamnesi_remota(s) and not _RX_SINTOMO_CHIARO.search(s):
            return "anamnesi_remota"
    except Exception:
        pass
    if _RX_ANAM_REMOTA_OK.search(s) and not _RX_SINTOMO_CHIARO.search(s):
        return "anamnesi_remota"
    if _RX_SINTOMO_CHIARO.search(s) or _RX_SINTOMO_ATTUALE.search(s):
        return "sintomo"
    if not evolutiva and re.search(r"(?i)\b(?:cervical\w*|dolore\s+cervical)\b", s):
        if _RX_SINTOMO_CHIARO.search(s) or len(s) > 40:
            return "sintomo"
        return "skip"
    if re.search(r"(?i)\b(consulenz|senza\s+beneficio|insoddisfacent|fisioterap|osteopat)\w*", s):
        if _RX_SINTOMO_CHIARO.search(s):
            return "sintomo"
        return "iter" if not evolutiva else "iter"
    if re.search(
        r"(?i)\b(farmaci\s+cronici|statine|cardioaspirina|metformina|ozempic|psa\s+elevato|diabete|coronarografia)\b",
        s,
    ):
        return "anamnesi_remota"
    return "skip"


def _append_unique(bucket: Dict[str, List[str]], key: str, line: str) -> None:
    s = (line or "").strip()
    if not s:
        return
    norm = re.sub(r"\s+", " ", s.lower())[:160]
    for existing in bucket.get(key) or []:
        if re.sub(r"\s+", " ", existing.lower())[:160] == norm:
            return
    bucket.setdefault(key, []).append(s)


def _dest_array(dest: str, *, evolutiva: bool) -> str:
    if dest == "sintomo":
        return "sintomi_attuali"
    if dest == "anamnesi_remota":
        return "anamnesi_patologica_remota"
    if dest == "esami":
        return "esami_referti_citati"
    if dest == "iter":
        return (
            "storia_recente_problema_attuale"
            if evolutiva
            else "sintomi_attuali"
        )
    return ""


def hygiene_estratto_smistamento_inplace(
    estr: Dict[str, List[str]], *, evolutiva: bool = False
) -> None:
    """Riordina righe fuori posto tra array S (motivo / anamnesi / iter / esami). S-SMIST-02."""
    if not isinstance(estr, dict):
        return
    pool: List[str] = []
    for key in (
        "sintomi_attuali",
        "anamnesi_patologica_remota",
        "storia_recente_problema_attuale",
        "esami_referti_citati",
    ):
        for line in estr.get(key) or []:
            s = str(line or "").strip()
            if not s:
                continue
            for chunk in split_riga_per_smistamento(s):
                if chunk.strip():
                    pool.append(chunk.strip())
        estr[key] = []

    for line in pool:
        dest = classifica_riga_subiettiva(line, evolutiva=evolutiva)
        if dest in ("piano_assessment", "skip"):
            continue
        target = _dest_array(dest, evolutiva=evolutiva)
        if target:
            _append_unique(estr, target, line)
    try:
        from core.subjective_esami_gate import hygiene_esami_estratto_inplace

        hygiene_esami_estratto_inplace(estr)
    except Exception:
        pass
    try:
        from core.anamnesi_remota_cleaner import clean_anamnesi_remota_on_estratto

        clean_anamnesi_remota_on_estratto(estr, log_audit=True)
    except Exception:
        pass


def filtra_sintomi_attuali_s_smist02_inplace(
    estr: Dict[str, Any],
    *,
    evolutiva: bool = False,
) -> None:
    """
    S-SMIST-02 leggero: pulisce solo ``sintomi_attuali`` (split + classifica).
    Non rilegge anamnesi/iter (evita effetti collaterali in compila SOAP).
    """
    if not isinstance(estr, dict):
        return
    raw = [str(x).strip() for x in (estr.get("sintomi_attuali") or []) if str(x).strip()]
    sintomi_out: List[str] = []
    for line in raw:
        for chunk in split_riga_per_smistamento(line):
            dest = classifica_riga_subiettiva(chunk, evolutiva=evolutiva)
            if dest == "sintomo":
                _append_unique({"sintomi_attuali": sintomi_out}, "sintomi_attuali", chunk)
            elif dest in ("anamnesi_remota", "esami", "iter"):
                target = _dest_array(dest, evolutiva=evolutiva)
                if target and target != "sintomi_attuali":
                    _append_unique(estr, target, chunk)
    estr["sintomi_attuali"] = sintomi_out


def applica_s_smist02_sintomi_attuali(
    estr: Dict[str, Any],
    *,
    evolutiva: bool = False,
    full_pool: bool = True,
) -> None:
    """Entry point S-SMIST-02. ``full_pool=True`` ri-smista tutti gli array S (sanitize)."""
    if isinstance(estr, dict) and estr.get("_referto_operatore_sintomi"):
        return
    if full_pool:
        hygiene_estratto_smistamento_inplace(estr, evolutiva=evolutiva)
    else:
        filtra_sintomi_attuali_s_smist02_inplace(estr, evolutiva=evolutiva)


def _extract_bullets_simple(blob: str) -> List[str]:
    lines: List[str] = []
    for ln in (blob or "").replace("\r\n", "\n").split("\n"):
        ln = ln.strip()
        if not ln:
            continue
        m = re.match(r"^[-*•]\s*(.+)$", ln)
        lines.append(m.group(1).strip() if m else ln)
    return [x for x in lines if x]


def sintesi_bullets_for_sintomi(sintesi: str) -> List[str]:
    """Dalla SINTESI CLINICA solo righe sintomo (no giudizio terapista / piano)."""
    out: List[str] = []
    for line in _extract_bullets_simple(sintesi or ""):
        if re.search(r"(?i)\bdistretti\s+attivi\s*:", line):
            continue
        if classifica_riga_subiettiva(line) == "sintomo":
            out.append(line)
    return out


def split_embedded_storia_prose(text: str) -> Tuple[str, str, str]:
    """Separa anamnesi remota da blocchi Iter/Esami incollati in un unico testo."""
    t = (text or "").replace("\r\n", "\n").strip()
    iter_part = ""
    esami_part = ""
    m_es = re.search(
        r"(?is)\besami[/\s]*referti\s+(?:in\s+anamnesi|citati)\s*:\s*(.*)$",
        t,
    )
    if m_es:
        esami_part = m_es.group(1).strip()
        t = t[: m_es.start()].strip()
    m_it = re.search(r"(?is)\biter\s+del\s+problema\s+attuale\s*:\s*(.*)$", t)
    if m_it:
        iter_part = m_it.group(1).strip()
        t = t[: m_it.start()].strip()
    return t, iter_part, esami_part
