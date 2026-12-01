# -*- coding: utf-8 -*-
"""
Formattazione ordinata della storia clinica SOAP (S).

Regola generale per ogni blocco:
  1. deduplica righe quasi identiche;
  2. collassa bullet frammento già contenuti in voci più complete;
  3. riordina secondo criterio clinico del blocco (salvo ``preserve_order=True``).

Blocchi e criteri di ordine:
  - **Anamnesi remota**: cronologico (infanzia/minorenne → età crescente → interventi);
  - **Comorbidità**: diagnosi/comorbidità → altro clinico → farmaci/terapia → monitoraggio;
  - **Esami**: laboratorio → imaging per distretto anatomico (testa→piede) → anno;
  - **Motivazioni percorso**: seduta corrente → sedute precedenti per data/numero.

``format_blocco_storia_clinica`` e ``format_storia_clinica_parsed`` sono l'entry point unico.
"""

from __future__ import annotations

import re
from typing import Callable, Dict, List, Optional, Tuple

BLOCCO_ANAMNESI_REMOTA = "anamnesi_remota"
BLOCCO_COMORBIDITA = "comorbidita"
BLOCCO_ESAMI = "esami"
BLOCCO_MOTIVAZIONI_PERCORSO = "motivazioni_percorso"

_RX_TRAUMA = re.compile(
    r"(?i)\b(incidente|commozion|frattura|ematoma|trauma|minorenne|17\s+anni|naso)\b"
)
_RX_ORTOPEDIA = re.compile(
    r"(?i)\b(coxartros|protesi|anca|gomito|spalla|epicondilit|artroscop|sperone|calcane|omero|scafoide|radio|polso)\b"
)
_RX_CHIRURGIA = re.compile(r"(?i)\b(intervent[oi]|addominal|chirurgic)\b")
_RX_COMORBIDITA = re.compile(
    r"(?i)\b(ipertension\w*|colesterol\w*|diabete\w*|psa\b|coronar\w*|calcificaz\w*|"
    r"stent\b|antipertens\w*|endometr\w*|emicran\w*|migraine)\b"
)
_RX_VITALI = re.compile(r"(?i)\b(altezza|peso|età|eta\s*\d)\b")
_RX_ITER_DUP_MOTIVO = re.compile(
    r"(?i)\b("
    r"limitazione.*(?:capo|testa)|"
    r"movimento del capo|"
    r"da\s+circa\s+1[,.]5\s+anni|"
    r"peggiorat\w*\s+progressiv|cervical\w*\s+peggiorat"
    r")\b"
)
_RX_ESAMI = re.compile(
    r"(?i)\b(rmn|tac|rx\b|ecodoppler|emocromo|pcr|uricem|fattore\s+reumatoide|esami\s+ematic)\b"
)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").lower().strip())[:120]


def _bucket_anamnesi(line: str) -> int:
    s = line or ""
    if _RX_VITALI.search(s):
        return 0
    if _RX_TRAUMA.search(s):
        return 1
    if _RX_ORTOPEDIA.search(s):
        return 2
    if _RX_CHIRURGIA.search(s):
        return 3
    return 4


def _dedupe_lines(lines: List[str], *, max_items: int = 24, min_len: int = 8) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []
    for raw in lines or []:
        s = re.sub(r"\s+", " ", str(raw or "").strip()).strip(" -")
        if len(s) < min_len:
            continue
        k = _norm(s)
        if k in seen:
            continue
        seen.add(k)
        out.append(s)
    return out[:max_items]


def collassa_bullet_ridondanti(lines: List[str]) -> List[str]:
    """Elimina bullet frammento già contenuti in voci più complete (tutti i blocchi)."""
    cleaned: List[str] = []
    for raw in lines or []:
        s = re.sub(r"\s+", " ", str(raw or "").strip()).strip(" -")
        if len(s) >= 4:
            cleaned.append(s)
    if len(cleaned) <= 1:
        return cleaned
    try:
        from core.anamnesi_master_core import _simile_fatto_anamnestico
    except Exception:
        _simile_fatto_anamnestico = None  # type: ignore
    out: List[str] = []
    for i, s in enumerate(cleaned):
        n = _norm(s)
        drop = False
        for j, other in enumerate(cleaned):
            if i == j:
                continue
            on = _norm(other)
            if n in on and len(n) < len(on) - 12:
                drop = True
                break
            if _simile_fatto_anamnestico and len(other) > len(s) + 8:
                if _simile_fatto_anamnestico(s, other):
                    drop = True
                    break
        if not drop:
            out.append(s)
    return out


collassa_bullet_anamnesi_ridondanti = collassa_bullet_ridondanti


_RX_ANAM_PIANO_LEAK = re.compile(
    r"(?i)\b("
    r"monitorare\s+(?:risposta|la\s+)|"
    r"rivalutare\s+(?:in\s+seduta|al\s+follow)|"
    r"confermare\s+al\s+follow"
    r")\b"
)
_RX_FARMACO_COMORB = re.compile(
    r"(?i)\b("
    r"mg|mcg|compress|cp\b|giorno|die\b|assun|"
    r"terapia\s+(?:con|cronica|sostitutiva|farmacolog\w*)|"
    r"farmacolog\w*|farmaco|"
    r"eutirox|euthyrox|levotirox|statine?\w*|metformin\w*|cardioaspirin\w*|antipertens|ozempic|"
    r"tachipirina|ramipril|jardiance|pantoprazol\w*|pantorc|lucen|arcoxia|mugiano|labcopsi|"
    r"bulldog|ipotiroid|ipp\b|farmaci\s+per|anti[\-\s]?infiamm|occasionale|al\s+bisogno"
    r")\b"
)
_RX_ANAM_SINTOMO_ATTUALE = re.compile(
    r"(?i)\b("
    r"sintomo\s+nuov|mai\s+provato\s+prima|"
    r"sensazione\s+di\s+(?:calore|bruciore|indolenzimento|formicolio|parestes)|"
    r"ridotta\s+sensibilit|bruciore\s+intenso|parestes\w*\s+al\s+risveglio|"
    r"limitazione\s+funzionale|"
    r"impossibil\w*\s+(?:ad?\s+)?(?:accavall|mettere|indossare|calz)|"
    r"difficolt[aà]\s+(?:a|ad|nell['\u2019]?)\s*"
    r"(?:accavall|mettere|indossare|calz|scendere|salire)|"
    r"\baccavall\w*|\bcalzin\w*"
    r")\b"
)
_RX_ANAM_FRAGMENTO_ASR = re.compile(
    r"(?i)^("
    r"seguita\s+da\s+(?:terapia|trattamento)|"
    r"prima\s+dell['\u2019]?intervento(?:\s+al\s+\w+)?|"
    r"mal\s+di\s+testa\s+meno\s+frequenti\s+dopo|"
    r"\([^)]+\):\s*rimozione\s+di\s+un\s+frammento"
    r")\.?\s*$"
)
# Discorso ASR / meta operatore — non sono fatti di anamnesi remota.
_RX_ANAM_RUMORE_DISCORSO = re.compile(
    r"(?i)("
    r"^cio[eè]\b|"
    r"^poi\s+ti\b|"
    r"^vediamo\b|"
    r"\bti\s+blocchi\b|"
    r"\bsi\s+deve\s+affidare\b|"
    r"\bpersone\s+competenti\b|"
    r"\binquadratura\b|"
    r"\bnon\s+te\s+l['\u2019.]?\s*ho\s+fatta\b|"
    r"\bpu[oò]\s+essere\s+anche\b|"
    r"\bte\s+l['\u2019.]?\s*ho\s+fatta\b"
    r")"
)
_RX_ANAM_ANCORA_CLINICA = re.compile(
    r"(?i)\b(?:"
    r"frattur\w*|microfrattur\w*|micro[\s\-]?frattur\w*|"
    r"traum\w*|intervent\w*|operat\w*|protes\w*|artroscop\w*|laparoscop\w*|lussaz\w*|distacco|"
    r"commozion\w*|ematoma\w*|chirurg\w*|menisc\w*|lca\b|lcp\b|coxartros\w*|artros\w*|"
    r"tiroidectom\w*|carcinom\w*|diagnosticat\w*|diagnosi|pregress\w*|incident\w*|epicondil\w*|"
    r"cartilagin\w*|femoro[- ]?rotul\w*|immobilizz\w*|"
    r"scafoide|omero|radio\b|polso|anca|spalla|gomito|cavigli\w*|"
    r"addominal\w*|ricostruz\w*|lesione\w*|patolog\w*|minorenne|adolescen\w*|"
    r"anni\s+fa|circa\s+\d{1,2}\s+anni"
    r")"
)
_RX_ANAM_DOLore_ATTUALE = re.compile(
    r"(?i)\b(?:dolore|fastidio)\b.{0,120}?\b(?:in\s+giornate\s+umide|durante\s+saltell|squat\s+profond)\b"
)
_RX_ANAM_EPISODIO_ACUTO_RECENTE = re.compile(
    r"(?i)\b("
    r"insorgenza\s+(?:di\s+)?(?:lombalgia|dolore\s+lombar)|"
    r"\b28\s+dicembre\b|massaggio\s+(?:thai\s+)?energico|"
    r"stazione\s+(?:seduta\s+)?prolungata|"
    r"giornat[ae]\s+umide|"
    r"persistit\w*\s+per\s+circa\s+un\s+mese|"
    r"seduta\s+odierna|motivo\s+(?:del\s+)?consulto\s+odiern"
    r")\b"
)
_RX_ANAM_STORICO = re.compile(
    r"(?i)\b("
    r"anni\s+fa|circa\s+\d|intervent\w*|operat\w*|chirurg\w*|tiroidectom\w*|episodio|"
    r"in\s+anamnesi|risolt[oa]|pregress|caduta|gravidanz|bite|brux|"
    r"occasionale|tendinit|sperone|calcane|artroscop\w*|epicondil|"
    r"traum\w*|protes\w*|artroscop\w*|meniscectom\w*|lca\b|lcp\b"
    r")\b"
)


def _pulisci_leak_intestazione_comorb(line: str) -> str:
    """Rimuove coda «Comorbidità e terapia cronica:» incollata da estrazione LLM."""
    s = re.sub(r"\s+", " ", str(line or "").strip()).strip(" ,;.")
    s = re.sub(r"(?i)\s*comorbidit[aà]\s+e\s+terapia\s+cronica\s*:?\s*$", "", s).strip(" ,;.")
    return s


_RX_ELenco_TERAPIA_COMa = re.compile(
    r"(?i)\b("
    r"cardioaspirina|metformin|farmaci\s+per|terapia|assume|mg\b|mcg\b|ipp\b|statine|"
    r"pantoprazol|pantorc|lucen|arcoxia|eutirox|ozempic|ramipril|jardiance|"
    r"anti[\-\s]?infiamm|antipertens|fibrillaz|aritmia|ipertension|diabete"
    r")\b"
)


def _sembr_elenco_terapia_coma(line: str) -> bool:
    """True se la riga sembra un elenco farmaci/comorbidità separato da virgole."""
    s = re.sub(r"(?i)^anamnesi\s*:\s*", "", str(line or "").strip()).strip(" ,;.")
    if s.count(",") < 2:
        return False
    if _RX_ELenco_TERAPIA_COMa.search(s):
        return True
    return bool(re.search(r"(?i)(?:\([^)]{2,40}\))\s*,", s))


def _split_coma_parentesi_consapevole(
    line: str,
    *,
    pulisci_pezzo: Optional[Callable[[str], str]] = None,
    min_pezzo: int = 3,
) -> List[str]:
    """Spezza un testo su virgole rispettando le parentesi."""
    s = str(line or "").strip().strip(" ,;.")
    if not s:
        return []
    clean = pulisci_pezzo or (lambda x: x)
    parts: List[str] = []
    depth = 0
    buf: List[str] = []
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == "," and depth == 0:
            piece = clean("".join(buf)).strip(" ,;.")
            if piece and len(piece) >= min_pezzo:
                parts.append(piece)
            buf = []
        else:
            buf.append(ch)
    tail = clean("".join(buf)).strip(" ,;.")
    if tail and len(tail) >= min_pezzo:
        parts.append(tail)
    return parts if len(parts) > 1 else [s]


def spezza_elenco_coma_clinico(line: str) -> List[str]:
    """
    Spezza monoliti «Farmaco A, Farmaco B, farmaci per X, …» in voci distinte.

    Rispetta le parentesi (es. «Pantorc (IPP)», «Lucen (al bisogno)»).
    """
    s = re.sub(r"(?i)^anamnesi\s*:\s*", "", str(line or "").strip()).strip(" ,;.")
    if not s:
        return []
    if not _sembr_elenco_terapia_coma(s):
        return [s]
    parts = _split_coma_parentesi_consapevole(
        s, pulisci_pezzo=_pulisci_leak_intestazione_comorb, min_pezzo=3
    )
    return parts if len(parts) > 1 else [s]


_RX_ELenco_ANAMNESI_COMa = re.compile(
    r"(?i)\b("
    r"frattur|trauma|incidente|intervent|operat|protes|artroplast|artroscop|"
    r"meniscectom|commozion|ematoma|coxartros|epicondil|sperone|minorenne|"
    r"\d{1,2}\s+anni|diagnosticat"
    r")\b"
)


def _sembr_elenco_anamnesi_coma(line: str) -> bool:
    s = re.sub(r"\s+", " ", str(line or "").strip()).strip(" ,;.")
    if s.count(",") < 2:
        return False
    if _RX_ELenco_ANAMNESI_COMa.search(s):
        return True
    if _RX_TRAUMA.search(s) and _RX_ORTOPEDIA.search(s):
        return True
    return False


def spezza_elenco_coma_anamnesi(line: str) -> List[str]:
    """Spezza monoliti anamnestici «evento A, evento B, …» in fatti distinti."""
    s = re.sub(r"\s+", " ", str(line or "").strip()).strip(" ,;.")
    if not s:
        return []
    if not _sembr_elenco_anamnesi_coma(s):
        return [s]
    parts = _split_coma_parentesi_consapevole(
        s, pulisci_pezzo=_strip_prefisso_anamnesi_narrativa, min_pezzo=8
    )
    return parts if len(parts) > 1 else [s]


def _spezza_bullet_runon_anamnesi(line: str) -> List[str]:
    """Spezza run-on anamnestici «A - B - C» e fatti distinti incollati senza separatore."""
    s = re.sub(r"\s+", " ", str(line or "").strip()).strip(" -")
    if not s:
        return []
    # Due etichette atomiche incollate: «Intervento… ernia… Endometriosi riferita»
    s = re.sub(
        r"(?i)(?<=[a-zàèéìòù0-9\)])\s+(?=(?:"
        r"Intervento\s+chirurgico|"
        r"Endometriosi|"
        r"Emicrania|"
        r"Frattura|"
        r"Trauma|"
        r"Circa\s+(?:\w+\s+)?(?:anni|mesi|settimane)\s+fa|"
        r"(?:Uno|Due|Tre|Quattro|Cinque|Sei|Sette|Otto|Nove|Dieci|\d+)\s+anni\s+fa|"
        r"Presenta\b|"
        r"Soffre\b|"
        r"Risolto\b|"
        r"Per\s+il\s+problema\b|"
        r"Diagnosticate?\b|"
        r"Sottopost[ao]|"
        r"Operat[aoe]\s+(?:per|di|due)|"
        r"Diagnosi\s+di|"
        r"Tiroidectom"
        r")\b)",
        "\n",
        s,
    )
    if "\n" in s:
        parts = [p.strip().rstrip(" ,;.") for p in s.split("\n") if p.strip()]
        if len(parts) > 1:
            return [p for p in parts if len(p) >= 8]
    if s.count(" - ") < 1 or len(s) < 36:
        return [s]
    parts = [p.strip().rstrip(" ,;.") for p in re.split(r"\s+-\s+", s) if p.strip()]
    if len(parts) <= 1:
        return [s]
    return [p for p in parts if len(p) >= 8]


def espandi_righe_anamnesi_remota(lines: List[str]) -> List[str]:
    """Normalizza anamnesi remota: spezza elenchi e run-on in fatti atomici.

    Righe già in canone P2 ``voce — … [WHO: …]`` restano atomiche (1 P2 = 1 bullet).
    """
    out: List[str] = []
    for raw in lines or []:
        s = str(raw or "").strip()
        if not s:
            continue
        if re.search(r"(?i)\[who:", s):
            out.append(re.sub(r"\s+", " ", s).strip())
            continue
        chunks = spezza_elenco_coma_anamnesi(s)
        if len(chunks) <= 1:
            chunks = [s]
        for chunk in chunks:
            for piece in _spezza_bullet_runon_anamnesi(chunk):
                piece = _strip_prefisso_anamnesi_narrativa(piece)
                if piece and len(piece) >= 8:
                    out.append(piece)
    return out


def espandi_righe_farmaci_comorbidita(lines: List[str]) -> List[str]:
    """Normalizza array comorbidità: spezza elenchi run-on separati da virgole."""
    out: List[str] = []
    for raw in lines or []:
        s = str(raw or "").strip()
        if not s:
            continue
        expanded = spezza_elenco_coma_clinico(s)
        out.extend(expanded if expanded else [s])
    return out


_RX_FARMACI_PER = re.compile(r"(?i)^farmaci\s+per\s+(.+)$")
_RX_GIA_CON_INDICAZIONE = re.compile(
    r"(?i)\b(?:per|in\s+terapia\s+per|indicat[oa]\s+per)\s+(?:il|la|l['\u2019])?\s*"
    r"(?:diabete|ipertension|aritmia|colesterol|reflusso|gastrit|ipotiroid|prevenzione)"
)

# (regex farmaco, regex indicazione nel pool diagnosi, etichetta indicazione)
_FARMACO_RX_INDICAZIONE: Tuple[Tuple[str, str, str], ...] = (
    (r"metformin\w*|ozempic|mugiaro|jardiance|bulldog", r"diabete", "diabete"),
    (r"cardioaspirin\w*", r"aritmia|fibrillaz|flutter", "aritmia"),
    (r"cardioaspirin\w*", r"ipertension|coronar|cardiopat|calcificaz", "prevenzione cardiovascolare"),
    (r"ramipril|antipertens|losartan|enalapril", r"ipertension", "ipertensione arteriosa"),
    (r"statine?\w*|atorvastat|rosuvastat", r"colesterol|ipercolesterolem", "ipercolesterolemia"),
    (r"pantoprazol\w*|pantorc|lucen|\bipp\b", r"reflusso|gastrit|dispepsia|ipp", "reflusso gastroesofageo / gastrite"),
    (r"arcoxia|anti[\-\s]?infiamm", r"dolore|infiamm|artros|tendinit", "dolore/infiammazione"),
    (r"eutirox|levotirox|euthyrox", r"ipotiroid|tiroidectom|tiroid", "ipotiroidismo"),
)


def _norm_indicazione_key(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").lower().strip())[:80]


def _riga_e_diagnosi_comorb(s: str) -> bool:
    t = str(s or "").strip()
    if not t:
        return False
    if _RX_FARMACI_PER.match(t):
        return False
    if re.search(r"(?i)^terapia\s+farmacologica\s+per\b", t):
        return False
    if _RX_DIAGNOSI_COMORB.search(t) or _RX_COMORBIDITA.search(t):
        if not _RX_FARMACO_COMORB.search(t):
            return True
        if re.search(
            r"(?i)\b(?:diagnosticat\w*|compensat\w*|in\s+terapia|sotto\s+controllo|elevato)\b",
            t,
        ):
            return True
    return False


def _riga_e_farmaco_comorb(s: str) -> bool:
    t = str(s or "").strip()
    if not t:
        return False
    if _RX_FARMACI_PER.match(t):
        return True
    if _riga_e_diagnosi_comorb(t):
        return False
    return bool(_is_farmaco_comorbidita_line(t))


def _trova_diagnosi_per_chiave(
    chiave: str,
    diagnosi: List[str],
    *,
    usate: set[str],
) -> str:
    k = _norm_indicazione_key(chiave)
    if not k:
        return ""
    for d in diagnosi:
        dk = _norm_indicazione_key(d)
        if dk in usate:
            continue
        if k in dk or dk in k or re.search(re.escape(k), dk, re.I):
            usate.add(dk)
            return d
        for token in re.split(r"[\s/]+", k):
            if len(token) >= 5 and re.search(re.escape(token), d, re.I):
                usate.add(dk)
                return d
    return ""


def _inferisci_indicazione_farmaco(
    farmaco: str,
    diagnosi: List[str],
    *,
    usate: set[str],
) -> str:
    low = str(farmaco or "").lower()
    # Farmaco già completo (prevenzione / canone WHO): non assorbire diagnosi
    if _RX_GIA_CON_INDICAZIONE.search(farmaco) or re.search(r"(?i)\[who:", farmaco):
        return ""
    fallback_label = ""
    for rx_farm, rx_ind, label in _FARMACO_RX_INDICAZIONE:
        if not re.search(rx_farm, low):
            continue
        if not fallback_label:
            fallback_label = label
        for d in diagnosi:
            dk = _norm_indicazione_key(d)
            if dk in usate:
                continue
            if not re.search(rx_ind, d, re.I):
                continue
            # Diagnosi già in canone P2 ([WHO:…]): resta bullet autonomo (es. ipertensione)
            if re.search(r"(?i)\[who:", d):
                continue
            usate.add(dk)
            return d
    if not diagnosi and fallback_label:
        return fallback_label
    return ""


def _formatta_farmaco_con_indicazione(farmaco: str, indicazione: str) -> str:
    f = str(farmaco or "").strip().rstrip(".")
    ind = str(indicazione or "").strip().rstrip(".")
    if not f:
        return ""
    if not ind:
        return f
    if _RX_GIA_CON_INDICAZIONE.search(f):
        return f
    if re.search(r"(?i)\bper\s+", f) and ind.lower() in f.lower():
        return f
    return f"{f} per {ind}"


def accoppia_farmaci_indicazioni_comorbidita(lines: List[str]) -> List[str]:
    """
    Collega farmaci/terapie alle comorbidità che ne motivano l'uso.

    Es.: «Metformina» + «Diabete tipo 2» → «Metformina per diabete tipo 2»;
    «farmaci per ipertensione» + diagnosi correlata → «Terapia farmacologica per ipertensione arteriosa».
    """
    expanded = espandi_righe_farmaci_comorbidita(list(lines or []))
    diagnosi: List[str] = []
    farmaci: List[str] = []
    altro: List[str] = []
    for raw in expanded:
        s = str(raw or "").strip()
        if not s:
            continue
        if _riga_e_diagnosi_comorb(s):
            diagnosi.append(s)
        elif _riga_e_farmaco_comorb(s):
            farmaci.append(s)
        else:
            altro.append(s)

    usate: set[str] = set()
    farmaci_out: List[str] = []
    for f in farmaci:
        m = _RX_FARMACI_PER.match(f)
        if m:
            chiave = str(m.group(1) or "").strip().rstrip(".")
            diag = _trova_diagnosi_per_chiave(chiave, diagnosi, usate=usate)
            if diag:
                farmaci_out.append(f"Terapia farmacologica per {diag}")
            else:
                farmaci_out.append(f"Terapia farmacologica per {chiave}")
            continue
        ind = _inferisci_indicazione_farmaco(f, diagnosi, usate=usate)
        farmaci_out.append(_formatta_farmaco_con_indicazione(f, ind))

    diagnosi_libere = [
        d for d in diagnosi if _norm_indicazione_key(d) not in usate
    ]
    return diagnosi_libere + farmaci_out + altro


def _spezza_bullet_runon(line: str) -> List[str]:
    """Spezza monoliti separati da trattini («A - B - C») in bullet distinti."""
    s = re.sub(r"\s+", " ", str(line or "").strip()).strip(" -")
    if not s:
        return []
    if len(s) < 100 or s.count(" - ") < 1:
        return [s]
    parts = [p.strip().rstrip(" ,;.") for p in re.split(r"\s+-\s+", s) if p.strip()]
    if len(parts) <= 1:
        return [s]
    return [p for p in parts if len(p) >= 10]


def _strip_prefisso_anamnesi_narrativa(line: str) -> str:
    """Rimuove etichette-narrativa («Per il profilo osteo-articolare…») mantenendo i fatti."""
    s = re.sub(r"\s+", " ", str(line or "").strip()).strip(" -")
    if not s:
        return ""
    s = re.sub(
        r"(?i)^per\s+il\s+profilo\s+osteo[\-\s]?articolare\s+e\s+traumatologico\s+dell.?età\s+adulta\s*:\s*",
        "",
        s,
    ).strip()
    return s


_RX_ANAM_META_SINTESI = re.compile(
    r"(?i)\b(?:"
    r"anamnesi\s+remota\s+ricca|ricca\s+di\s+traumi|ricca\s+di\s+interventi|"
    r"molti\s+traumi|vari\s+interventi|numeros[oi]\s+traumi|"
    r"storia\s+di\s+traumi\s+multipli|anamnesi\s+ricca\s+di"
    r")\b"
)


def depura_riga_meta_anamnesi_sintesi(line: str) -> str:
    """
    Elimina preamboli meta («Anamnesi remota ricca di traumi…») e conserva solo il fatto.

    Le sintesi LLM compaiono complete ma mascherano l'assenza degli altri eventi citati
    nel colloquio: vanno sostituite dalle righe atomiche, non lasciate come placeholder.
    """
    s = re.sub(r"\s+", " ", str(line or "").strip()).strip(" -")
    if not s:
        return ""
    if not _RX_ANAM_META_SINTESI.search(s):
        return s
    if ":" in s:
        tail = s.split(":", 1)[1].strip().rstrip(".")
        if len(tail) >= 10 and not _RX_ANAM_META_SINTESI.search(tail):
            return tail
    m = re.search(r"(?i)(?:traumi\s+e\s+interventi|traumi|interventi)\s*:\s*(.+)$", s)
    if m:
        tail = str(m.group(1) or "").strip().rstrip(".")
        if len(tail) >= 10:
            return tail
    return ""


def _is_riga_esclusa_anamnesi_remota(
    line: str,
    *,
    preserva_voci_curate: bool = False,
) -> bool:
    """True se la riga non appartiene all'anamnesi remota.

    ``preserva_voci_curate=True``: la riga arriva da un testo già curato
    (``storia_clinica`` persistita / voci digitate nel profilo paziente), non
    da estrazione ASR. Restano i filtri anti-rumore, ma non si scarta più una
    riga solo perché è corta o priva di «ancora clinica» da corpus
    («Appendicectomia nel 2015», «Diabete»): sarebbe una perdita silenziosa.
    """
    s = _strip_prefisso_anamnesi_narrativa(line)
    if _RX_ANAM_META_SINTESI.search(s):
        dep = depura_riga_meta_anamnesi_sintesi(s)
        if not dep:
            return True
        s = dep
    if not s or len(s) < (3 if preserva_voci_curate else 8):
        return True
    try:
        from core.anamnesi_master_core import _rumore_esplicito_anamnesi_remota

        if _rumore_esplicito_anamnesi_remota(s):
            return True
    except Exception:
        pass
    try:
        from core.soap_subjective_separation import is_contenuto_dinamico_seduta

        if is_contenuto_dinamico_seduta(s):
            return True
    except Exception:
        pass
    try:
        from core.step1_storia_filter import is_piano_hint_line

        if is_piano_hint_line(s) or _RX_ANAM_PIANO_LEAK.search(s):
            return True
    except Exception:
        if _RX_ANAM_PIANO_LEAK.search(s):
            return True
    try:
        from core.step1_soggettivo_split import is_step1_section_placeholder

        if is_step1_section_placeholder(s):
            return True
    except Exception:
        pass
    try:
        from core.anamnesi_ipotesi_filter import is_ipotesi_o_non_confermata_anamnesi

        if is_ipotesi_o_non_confermata_anamnesi(s):
            return True
    except Exception:
        pass
    if _RX_ANAM_FRAGMENTO_ASR.match(s):
        return True
    if _RX_ANAM_RUMORE_DISCORSO.search(s):
        return True
    # Senza ancora clinica (trauma/intervento/diagnosi) → fuori dalla remota.
    if (
        not preserva_voci_curate
        and not _RX_ANAM_ANCORA_CLINICA.search(s)
        and not _RX_ANAM_STORICO.search(s)
    ):
        if len(s) < 80 or re.search(r"(?i)\b(?:tu|ti|te|noi|vediamo|forse)\b", s):
            return True
    if _RX_ANAM_EPISODIO_ACUTO_RECENTE.search(s):
        return True
    if _RX_ANAM_SINTOMO_ATTUALE.search(s):
        return True
    try:
        from core.step1_soggettivo_split import is_riga_limitazione_funzionale_paziente

        if is_riga_limitazione_funzionale_paziente(s):
            return True
    except Exception:
        pass
    if _RX_ANAM_DOLore_ATTUALE.search(s):
        return True
    if re.search(r"(?i)\b(?:dolore|bruciore|fastidio|parestes|indolenzimento)\b", s):
        try:
            from core.anamnesi_remota_eventi import is_evento_chirurgico_o_trauma

            if is_evento_chirurgico_o_trauma(s):
                return False
        except Exception:
            pass
        if re.search(r"(?i)\boccasionale\b", s) and re.search(
            r"(?i)\b(tendinit|sperone|calcane|quadricip)\w*", s
        ):
            return False
        if not _RX_ANAM_STORICO.search(s):
            return True
    if re.match(
        r"(?i)^(?:accertamenti\s+e\s+percorsi\s+pregressi|iter\s+del\s+problema)\s*:?\s*$",
        s,
    ):
        return True
    if re.match(
        r"(?i)^evoluzione\s+rispetto\s+(?:alla\s+)?seduta\s+precedente\s*:?\s*$",
        s,
    ):
        return True
    return False


def _is_farmaco_comorbidita_line(line: str) -> bool:
    s = str(line or "").strip()
    if not s or not _RX_FARMACO_COMORB.search(s):
        if not (_RX_COMORBIDITA.search(s) or _RX_DIAGNOSI_COMORB.search(s)):
            return False
    if re.search(
        r"(?i)\b(?:intervent|operat(?:o|a|i|e)?|frattur|protes|trauma|distacco\s+tendin)\b",
        s,
    ):
        return False
    return True


def smista_righe_anamnesi_remota(
    lines: List[str],
    *,
    preserva_voci_curate: bool = False,
) -> Tuple[List[str], List[str]]:
    """
    Pulisce anamnesi remota: spezza monoliti, esclude meta/piano/sintomi, smista farmaci.
    Returns (anamnesi_remota, righe_da_comorbidita).

    ``preserva_voci_curate=True`` su testo già curato (storia persistita / voci
    del profilo paziente): vedi ``_is_riga_esclusa_anamnesi_remota``.
    """
    expanded: List[str] = []
    for raw in lines or []:
        s = str(raw or "").strip()
        if not s:
            continue
        chunks = espandi_righe_anamnesi_remota([s])
        if len(chunks) == 1 and chunks[0] == s:
            for chunk in _spezza_bullet_runon(s):
                expanded.extend(_spezza_monolite_anamnesi_narrativa(chunk))
        else:
            expanded.extend(chunks)
    anam: List[str] = []
    comorb: List[str] = []
    for s in expanded:
        s = _strip_prefisso_anamnesi_narrativa(s)
        s = _pulisci_leak_intestazione_comorb(s)
        if not s:
            continue
        # Prima smista farmaci/comorbidità: non devono passare dal filtro «ipotesi anamnesi»
        # (es. «PSA riferito…» è valido in comorbidità, non in remota).
        if _is_farmaco_comorbidita_line(s):
            comorb.append(s)
            continue
        # Lean remota cleaner: keep clear baggage; drop/move imaging, osteo, episodic w/o cue.
        try:
            from core.anamnesi_remota_cleaner import classify_anamnesi_remota_item

            _dec = classify_anamnesi_remota_item(s)
            if _dec.action == "keep":
                anam.append(s)
                continue
            if _dec.action in ("drop", "move"):
                continue
        except Exception:
            pass
        try:
            from core.anamnesi_ipotesi_filter import normalizza_riga_anamnesi_confermata

            s = normalizza_riga_anamnesi_confermata(s)
        except Exception:
            pass
        if not s or _is_riga_esclusa_anamnesi_remota(
            s, preserva_voci_curate=preserva_voci_curate
        ):
            continue
        anam.append(s)
    return anam, comorb


_RX_NARRATIVE_SECTION = re.compile(
    r"(?i)^("
    r"minorenne:|"
    r"a\s+\d{1,2}\s+anni:|"
    r"per\s+il\s+profilo\s+osteo[\-\s]articolare|"
    r"interventi\s+chirurgici"
    r")"
)


def _spezza_monolite_anamnesi_narrativa(line: str) -> List[str]:
    """Spezza un bullet unico con più blocchi cronologici già etichettati."""
    s = re.sub(r"\s+", " ", str(line or "").strip()).strip(" -")
    if len(s) < 120 or not _RX_NARRATIVE_SECTION.search(s):
        return [s] if s else []
    parts = re.split(
        r"(?<=[.;])\s+(?=(?:Minorenne:|A\s+\d{1,2}\s+anni:|Per il profilo osteo[\-\s]articolare|Interventi chirurgici))",
        s,
        flags=re.IGNORECASE,
    )
    out = [p.strip().rstrip(" ,;.") for p in parts if p and p.strip()]
    return out if len(out) > 1 else ([s] if s else [])


def _normalizza_blocco(
    lines: List[str],
    *,
    ordina: Callable[[List[str]], List[str]],
    min_len: int = 8,
    max_items: int = 24,
    preserve_order: bool = False,
) -> List[str]:
    cleaned = _dedupe_lines(collassa_bullet_ridondanti(list(lines or [])), min_len=min_len, max_items=max_items)
    if preserve_order or not cleaned:
        return cleaned
    return ordina(cleaned)


def _ordina_anamnesi_remota_cronologica(lines: List[str]) -> List[str]:
    """
    Ordine di lettura APR: età/tempo se presenti, altrimenti famiglia clinica
    (traumi → interventi → patologie → terapie); a parità preserva insert order.
    """

    def _chiave(idx_testo: Tuple[int, str]) -> tuple:
        idx, testo = idx_testo
        try:
            from core.anamnesi_master_core import _chiave_ordinamento_anamnesi_remota

            return (*_chiave_ordinamento_anamnesi_remota(testo), idx)
        except Exception:
            return (2, 50, 9, _norm(testo), testo, idx)

    return [t for _, t in sorted(enumerate(lines), key=_chiave)]


def _rimuovi_header_anamnesi_vuoti(lines: List[str]) -> List[str]:
    out: List[str] = []
    for s in lines or []:
        if re.match(r"(?i)^interventi\s+chirurgici(?:\s+addominali)?\s*:?\s*$", s.strip()):
            if any(len(x) > len(s) + 20 for x in lines if x != s):
                continue
        out.append(s)
    return out


def _pulisci_coda_trattamento_orfana(line: str) -> str:
    """Rimuove coda «, Trattamento» lasciata da split errati su «Trattamento con …»."""
    s = re.sub(r"\s+", " ", str(line or "").strip()).strip(" -")
    s = re.sub(r"(?i),\s*trattament\w*$", "", s).strip(" ,;.")
    return s


def _consolida_voci_tiroide(lines: List[str]) -> List[str]:
    """Unisce frammenti tiroidectomia / iodio radioattivo già spezzati in anamnesi."""
    if not lines:
        return lines
    cleaned = [
        _pulisci_coda_trattamento_orfana(ln)
        for ln in lines
        if str(ln or "").strip()
    ]
    tiroid_idxs: List[int] = []
    iodio_idxs: List[int] = []
    for i, ln in enumerate(cleaned):
        low = ln.lower()
        if re.search(r"(?i)\btiroidectom", low):
            tiroid_idxs.append(i)
        elif re.search(r"(?i)\biodio\s+radioattiv", low) and re.search(
            r"(?i)\bcarcinom\w*\s+tiroideo", low
        ):
            iodio_idxs.append(i)
    if not tiroid_idxs or not iodio_idxs:
        return cleaned
    i_main = tiroid_idxs[0]
    main = cleaned[i_main]
    iodio = cleaned[iodio_idxs[0]]
    if "iodio" not in main.lower():
        iodio_clause = iodio[0].lower() + iodio[1:] if iodio else iodio
        if re.search(r"(?i)\btrattament\w*\s*$", main):
            main = f"{main} con {iodio_clause}"
        else:
            main = f"{main}, trattamento con {iodio_clause}"
    drop = {iodio_idxs[0]}
    out: List[str] = []
    for i, ln in enumerate(cleaned):
        if i in drop:
            continue
        out.append(main if i == i_main else ln)
    return out


_RX_VOCE_ANAMNESI_IN_COMORB = re.compile(
    r"(?i)\b("
    r"tiroidectom|iodio\s+radioattiv|carcinom\w*\s+tiroideo|"
    r"intervent\w*|operat\w*|artroscop\w*|protes\w*|meniscectom\w*|"
    r"frattur\w*\s+(?:di\s+)?(?:femore|omero|scafoide|radio)|"
    r"ricostruz\w*\s+(?:del\s+)?(?:lca|lcp|legament)"
    r")\b"
)


def _promuovi_voci_cliniche_da_comorb_ad_anam(
    anam: List[str],
    comorb: List[str],
) -> Tuple[List[str], List[str]]:
    """Interventi/percorso tiroideo finiti per errore in comorbidità → anamnesi remota."""
    anam_out = list(anam or [])
    com_out: List[str] = []
    for ln in comorb or []:
        s = str(ln or "").strip()
        if not s:
            continue
        if _RX_VOCE_ANAMNESI_IN_COMORB.search(s) and not _is_farmaco_comorbidita_line(s):
            anam_out.append(s)
        else:
            com_out.append(s)
    return anam_out, com_out


def format_anamnesi_bullets(
    lines: List[str],
    *,
    preserve_order: bool = False,
    preserva_voci_curate: bool = False,
) -> List[str]:
    """Ordine cronologico (infanzia → età adulta → interventi); collassa duplicati.

    Con ``preserve_order=True`` (edit operatore / canone P2 voce+[WHO:]): niente espandi
    né collassa aggressivo — solo dedupe esatto, così Salva non spezza i bullet.
    """
    if preserve_order:
        cleaned: List[str] = []
        seen: set[str] = set()
        for raw in lines or []:
            s = re.sub(r"\s+", " ", str(raw or "").strip()).strip(" -")
            if len(s) < 4:
                continue
            k = _norm(s)
            if k in seen:
                continue
            seen.add(k)
            cleaned.append(s)
        return cleaned

    lines = espandi_righe_anamnesi_remota(list(lines or []))
    depurati: List[str] = []
    for raw in lines:
        piece = depura_riga_meta_anamnesi_sintesi(str(raw or ""))
        if piece:
            depurati.append(piece)
    anam_lines, comorb_spill = smista_righe_anamnesi_remota(
        depurati, preserva_voci_curate=preserva_voci_curate
    )
    anam_lines, comorb_spill = _promuovi_voci_cliniche_da_comorb_ad_anam(
        anam_lines, comorb_spill
    )
    for spill in comorb_spill:
        if re.search(
            r"(?i)\b(?:artroscop|intervent|operat|epicondil|protes|frattur|trauma)\w*",
            spill,
        ):
            cleaned = _pulisci_leak_intestazione_comorb(spill)
            if cleaned and cleaned not in anam_lines:
                anam_lines.append(cleaned)
    cleaned = _dedupe_lines(
        collassa_bullet_ridondanti(anam_lines),
        min_len=3 if preserva_voci_curate else 8,
    )
    cleaned = _consolida_voci_tiroide(cleaned)
    cleaned = _rimuovi_header_anamnesi_vuoti(cleaned)
    return _ordina_anamnesi_remota_cronologica(cleaned)


_RX_ANAM_BULLET_BLOB = re.compile(r"(?m)^\s*[-*•]")


def compila_testo_anamnesi_baseline(
    blob_or_lines,
    *,
    preserve_order: bool = False,
) -> str:
    """
    Anamnesi patologica remota: eventi ordinati cronologicamente, raggruppati per fase
    (dati anagrafici/traumi giovanili → profilo adulto → interventi).
    """
    if isinstance(blob_or_lines, list):
        lines = [str(x).strip() for x in blob_or_lines if str(x).strip()]
    else:
        blob = str(blob_or_lines or "").strip()
        if not blob:
            return ""
        if (
            not _RX_ANAM_BULLET_BLOB.search(blob)
            and len(blob) > 160
            and re.search(r"\n\s*\n", blob)
        ):
            return blob
        lines = _lines_from_anamnesi_blob(blob)
    if not lines:
        return ""
    formatted = format_anamnesi_bullets(lines, preserve_order=preserve_order)
    if not formatted:
        return ""
    grouped: Dict[int, List[str]] = {}
    for ln in formatted:
        grouped.setdefault(_bucket_anamnesi(ln), []).append(ln)
    blocks: List[str] = []
    for bucket in sorted(grouped.keys()):
        bullets = "\n".join(
            f"- {x.lstrip('-•* ').strip()}" for x in grouped[bucket] if x.strip()
        )
        if bullets:
            blocks.append(bullets)
    return "\n\n".join(blocks)


_RX_DIAGNOSI_COMORB = re.compile(
    r"(?i)\b("
    r"ipertension\w*|diabete\w*|ipercolesterolemia|comorbid|insufficienz\w*|aritmia|cardiopat\w*|"
    r"ipotiroid\w*|ipertrofia\s+prostatic\w*|osteoartr\w*|fibromialg\w*|epatopat\w*|nefropat\w*|"
    r"endometr\w*|emicran\w*"
    r")\b"
)
_RX_MONITORAGGIO_COMORB = re.compile(
    r"(?i)\b(monitoraggio|follow[\-\s]?up|controllo\s+periodic\w*|seguenza\s+ambulator\w*)\b"
)


def _bucket_comorbidita(line: str) -> int:
    s = line or ""
    if re.search(
        r"(?i)^(?:eutirox|metformin|cardioaspirin|ramipril|pantorc|lucen|arcoxia|ozempic|"
        r"statine?\w*|atorvastat|rosuvastat|jardiance|mugiaro|bulldog|terapia\s+farmacologica)\b",
        s,
    ):
        if _RX_MONITORAGGIO_COMORB.search(s):
            return 3
        return 2
    if _RX_FARMACO_COMORB.search(s) and re.search(r"(?i)\bper\s+", s):
        if _RX_MONITORAGGIO_COMORB.search(s):
            return 3
        return 2
    if _RX_DIAGNOSI_COMORB.search(s) or _RX_COMORBIDITA.search(s):
        return 0
    if _RX_MONITORAGGIO_COMORB.search(s):
        return 3
    if _RX_FARMACO_COMORB.search(s):
        return 2
    return 1


def _ordina_comorbidita(lines: List[str]) -> List[str]:
    return sorted(lines, key=lambda x: (_bucket_comorbidita(x), _norm(x)))


_RX_COMORB_META_RUMORE = re.compile(
    r"(?i)^("
    r"paziente\s+di\s+\d+\s+anni|"
    r"anamnesi\s+di\s+(?:tiroidectom|intervent|operat)|"
    r"non\s+assunzione\s+di\s+farmaci|"
    r"nessun\s+altro\s+farmaco|"
    r"scelta\s+di\s+non\s+assumere|"
    r"non\s+assume\s+farmaci|"
    r"comorbidit[aà]\s+e\s+terapia\s+cronica\s*:?\s*$"
    r")"
)


def is_riga_non_comorbidita(line: str) -> bool:
    """True se la riga non appartiene al blocco comorbidità e terapia cronica."""
    s = str(line or "").strip()
    if not s or len(s) < 4:
        return True
    if _RX_COMORB_META_RUMORE.search(s):
        return True
    if _RX_ANAM_RUMORE_DISCORSO.search(s):
        return True
    if _RX_DIAGNOSI_COMORB.search(s) or _RX_COMORBIDITA.search(s) or _RX_FARMACO_COMORB.search(s):
        if len(s) >= 4:
            return False
    if _RX_MONITORAGGIO_COMORB.search(s):
        return False
    # Non applicare il requisito «ancora clinica» (vale solo per anamnesi remota).
    try:
        from core.soap_subjective_separation import is_contenuto_dinamico_seduta

        if is_contenuto_dinamico_seduta(s):
            return True
    except Exception:
        pass
    if re.search(
        r"(?i)\b(?:"
        r"in\s+seduta|mobilizzaz\w*|tecniche\s+di\s+forzatura|"
        r"valutazione\s+della\s+forza|esecuzione\s+di\s+mobilizz"
        r")\b",
        s,
    ):
        return True
    # Sintomi/piano tipici di anamnesi-spill, senza il gate ancora-clinica.
    if _RX_ANAM_PIANO_LEAK.search(s) or _RX_ANAM_SINTOMO_ATTUALE.search(s):
        return True
    if re.search(
        r"(?i)\b(?:dolore|bruciore|fastidio|parestes|indolenzimento|sensazione\s+di)\b",
        s,
    ) and not _RX_FARMACO_COMORB.search(s):
        return True
    return False


def filtra_righe_comorbidita(lines: List[str]) -> List[str]:
    """Rimuove sintomi, demografia e voci anamnesi spurie dal blocco comorbidità."""
    out: List[str] = []
    for raw in espandi_righe_farmaci_comorbidita(lines or []):
        s = str(raw or "").strip()
        if not s or is_riga_non_comorbidita(s):
            continue
        out.append(s)
    return out


def format_comorbidita_bullets(lines: List[str], *, preserve_order: bool = False) -> List[str]:
    """Ordine: diagnosi/comorbidità → altro clinico → farmaci/terapia → monitoraggio.

    Con ``preserve_order=True`` non accoppia farmaci↔indicazioni (evita di fondere
    HTN nella cardioaspirina dopo ripopola canone).
    """
    raw = list(lines or [])
    if preserve_order:
        cleaned: List[str] = []
        seen: set[str] = set()
        for item in raw:
            s = re.sub(r"\s+", " ", str(item or "").strip()).strip(" -")
            if len(s) < 4:
                continue
            k = _norm(s)
            if k in seen:
                continue
            seen.add(k)
            cleaned.append(s)
        return cleaned
    paired = accoppia_farmaci_indicazioni_comorbidita(raw)
    cleaned = filtra_righe_comorbidita(paired)
    return _normalizza_blocco(
        cleaned,
        ordina=_ordina_comorbidita,
        min_len=4,
        max_items=20,
        preserve_order=False,
    )


_RX_ANNO = re.compile(r"\b(20\d{2}|19\d{2})\b")
_RX_DISTRETTO_ESAME = (
    (0, re.compile(r"(?i)\b(emocromo|ematic\w*|pcr\b|uricem\w*|biochim\w*|fattore\s+reumatoide|colesterol\w*|glicem\w*)\b")),
    (1, re.compile(r"(?i)\b(cervical\w*|cervic\w*)\b")),
    (2, re.compile(r"(?i)\b(dorsal\w*|torac\w*)\b")),
    (3, re.compile(r"(?i)\b(lomb\w*|rachide\s+lomb|LS\b)\b")),
    (4, re.compile(r"(?i)\b(bacino|anca|articolazione\s+cox\w*)\b")),
    (5, re.compile(r"(?i)\b(ginocchio|rotul\w*|menisc\w*)\b")),
    (6, re.compile(r"(?i)\b(spalla|cuffia|omero\w*)\b")),
    (7, re.compile(r"(?i)\b(gomito|epicondil\w*)\b")),
    (8, re.compile(r"(?i)\b(polso|mano|scafoide)\b")),
    (9, re.compile(r"(?i)\b(caviglia|piede|tendine\s+d.?achille)\b")),
)


def _chiave_esame(line: str) -> tuple:
    s = line or ""
    low = s.lower()
    if re.search(r"(?i)\b(emocromo|ematic\w*|pcr\b|uricem\w*|biochim\w*|esami\s+ematic\w*)\b", low):
        tipo = 0
    else:
        tipo = 1
    dist = 50
    for rank, rx in _RX_DISTRETTO_ESAME:
        if rank == 0:
            continue
        if rx.search(low):
            dist = rank
            break
    anno = 9999
    m = _RX_ANNO.search(low)
    if m:
        anno = int(m.group(1))
    return (tipo, dist, anno, _norm(s))


def _ordina_esami(lines: List[str]) -> List[str]:
    return sorted(lines, key=_chiave_esame)


def _estrai_righe_esame(raw: List[str]) -> List[str]:
    out: List[str] = []
    for item in raw or []:
        s = str(item or "").strip()
        if not s:
            continue
        for chunk in re.split(r"(?<=[.;])\s+|\s*-\s+(?=[A-ZÀ-Ü])", s):
            c = chunk.strip().lstrip("-").strip()
            if len(c) < 6:
                continue
            if _RX_ESAMI.search(c) or re.search(r"(?i)\besami\b", c):
                out.append(c)
            elif re.search(r"(?i)^(cervical|bacino|rachide|lomb)", c) and re.search(
                r"(?i)\b(rx|tac|rmn|rm\b)\b", c
            ):
                out.append(c)
            elif re.search(r"(?i)\b(rmn|\brm\b|tac|\brx\b|risonanza|emocromo|pcr)\b", c):
                out.append(c)
            elif re.search(r"(?i)\b(refert[oa]|esami?\s+(?:ematic|del\s+sangue))\b", c):
                out.append(c)
    return out if out else [str(x).strip() for x in raw if str(x).strip()]


def format_esami_bullets(lines: List[str], *, preserve_order: bool = False) -> List[str]:
    """Ordine: laboratorio → imaging per distretto (testa→piede) → anno crescente."""
    expanded = _estrai_righe_esame(list(lines or []))
    return _normalizza_blocco(
        expanded,
        ordina=_ordina_esami,
        min_len=6,
        max_items=16,
        preserve_order=preserve_order,
    )


def _chiave_motivazione_percorso(line: str) -> tuple:
    s = str(line or "").strip()
    low = s.lower()
    if re.search(r"(?i)^seduta\s+corrente", low):
        return (0, 0, _norm(s))
    m_num = re.search(r"(?i)seduta\s+(\d+)", low)
    if m_num:
        return (1, int(m_num.group(1)), _norm(s))
    m_date = re.search(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})", s)
    if m_date:
        y = int(m_date.group(3))
        if y < 100:
            y += 2000 if y < 50 else 1900
        return (1, y * 10000 + int(m_date.group(2)) * 100 + int(m_date.group(1)), _norm(s))
    return (2, 999999, _norm(s))


def _ordina_motivazioni_percorso(lines: List[str]) -> List[str]:
    return sorted(lines, key=_chiave_motivazione_percorso)


def format_motivazioni_percorso_bullets(lines: List[str], *, preserve_order: bool = False) -> List[str]:
    """Ordine: seduta corrente → sedute precedenti per data/numero."""
    return _normalizza_blocco(
        lines,
        ordina=_ordina_motivazioni_percorso,
        min_len=8,
        max_items=16,
        preserve_order=preserve_order,
    )


def format_blocco_storia_clinica(
    blocco: str,
    lines: List[str],
    *,
    preserve_order: bool = False,
    preserva_voci_curate: bool = False,
) -> List[str]:
    """Entry point unico per ordinare/dedupare i blocchi di ``storia_clinica``."""
    key = (blocco or "").strip().lower()
    if key == BLOCCO_ANAMNESI_REMOTA:
        return format_anamnesi_bullets(
            lines,
            preserve_order=preserve_order,
            preserva_voci_curate=preserva_voci_curate,
        )
    if key == BLOCCO_COMORBIDITA:
        return format_comorbidita_bullets(lines, preserve_order=preserve_order)
    if key == BLOCCO_ESAMI:
        return format_esami_bullets(lines, preserve_order=preserve_order)
    if key == BLOCCO_MOTIVAZIONI_PERCORSO:
        return format_motivazioni_percorso_bullets(lines, preserve_order=preserve_order)
    return _normalizza_blocco(lines, ordina=lambda xs: sorted(xs, key=_norm), preserve_order=preserve_order)


def format_storia_clinica_parsed(
    parsed: Dict[str, List[str]],
    *,
    preserve_order: bool = False,
    preserva_voci_curate: bool = False,
) -> Dict[str, List[str]]:
    """Applica le regole di ordine a tutti i blocchi strutturati della storia."""
    rem_raw = parsed.get(BLOCCO_ANAMNESI_REMOTA) or []
    if isinstance(rem_raw, str):
        rem_raw = _lines_from_anamnesi_blob(rem_raw)
    com_raw = parsed.get(BLOCCO_COMORBIDITA) or []
    if isinstance(com_raw, str):
        com_raw = _lines_from_anamnesi_blob(com_raw)
    ex_raw = parsed.get(BLOCCO_ESAMI) or []
    if isinstance(ex_raw, str):
        ex_raw = _lines_from_anamnesi_blob(ex_raw)

    try:
        from core.subjective_esami_gate import gate_esami_storia_parsed

        parsed_gate = gate_esami_storia_parsed(
            {
                BLOCCO_ANAMNESI_REMOTA: rem_raw,
                BLOCCO_COMORBIDITA: com_raw,
                BLOCCO_ESAMI: ex_raw,
            }
        )
        rem_raw = parsed_gate.get(BLOCCO_ANAMNESI_REMOTA) or rem_raw
        com_raw = parsed_gate.get(BLOCCO_COMORBIDITA) or com_raw
        ex_raw = parsed_gate.get(BLOCCO_ESAMI) or ex_raw
    except Exception:
        pass

    anam_only, spill_com = smista_righe_anamnesi_remota(
        list(rem_raw), preserva_voci_curate=preserva_voci_curate
    )
    com_merged = filtra_righe_comorbidita(list(com_raw) + list(spill_com))
    anam_only, com_merged = _promuovi_voci_cliniche_da_comorb_ad_anam(anam_only, com_merged)
    if not preserve_order:
        com_merged = filtra_righe_comorbidita(com_merged)

    return {
        BLOCCO_ANAMNESI_REMOTA: format_blocco_storia_clinica(
            BLOCCO_ANAMNESI_REMOTA,
            anam_only,
            preserve_order=preserve_order,
            preserva_voci_curate=preserva_voci_curate,
        ),
        BLOCCO_COMORBIDITA: format_blocco_storia_clinica(
            BLOCCO_COMORBIDITA, com_merged, preserve_order=preserve_order
        ),
        BLOCCO_ESAMI: format_blocco_storia_clinica(
            BLOCCO_ESAMI, list(ex_raw), preserve_order=preserve_order
        ),
    }


def _filter_iter_vs_motivo(lines: List[str], motivo_blob: str) -> List[str]:
    mb = _norm(motivo_blob)
    out: List[str] = []
    for raw in lines or []:
        s = re.sub(r"\s+", " ", str(raw or "").strip()).strip(" -")
        if len(s) < 8:
            continue
        if re.search(r"(?i)\bmotivo\s+di\s+consulto\s+primario\b", s):
            continue
        if _RX_ITER_DUP_MOTIVO.search(s) and mb:
            core = _norm(re.sub(r"(?i)^motivo\s+di\s+consulto\s+primario\s*:\s*", "", s))
            if core and (core[:50] in mb or mb[:50] in core):
                continue
        out.append(s)
    return _dedupe_lines(out, max_items=10)


def _lines_from_anamnesi_blob(blob: str) -> List[str]:
    lines: List[str] = []
    for raw in (blob or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^[-*•]\s*(.+)$", line)
        if m:
            lines.append(m.group(1).strip())
            continue
        for pezzo in re.split(r"(?<=[.!?])\s+-\s+", line):
            p = pezzo.strip().lstrip("-").strip()
            if len(p) > 10:
                lines.append(p)
    return espandi_righe_anamnesi_remota(lines)


def format_storia_sections(
    anamnesi_text: str,
    iter_text: str,
    esami_text: str,
    *,
    motivo_blob: str = "",
) -> Tuple[str, str, str]:
    """
    Riordina bullet anamnesi, filtra iter duplicato del motivo, separa esami.
    Input: testo con bullet «- » o righe nude.
    """

    def _to_lines(blob: str) -> List[str]:
        lines: List[str] = []
        for ln in (blob or "").replace("\r\n", "\n").split("\n"):
            ln = ln.strip()
            if not ln:
                continue
            m = re.match(r"^[-*•]\s*(.+)$", ln)
            lines.append((m.group(1) if m else ln).strip())
        return lines

    anam = format_anamnesi_bullets(_to_lines(anamnesi_text))
    it = _filter_iter_vs_motivo(_to_lines(iter_text), motivo_blob)
    ex = format_esami_bullets(_to_lines(esami_text))

    def _bullets(lines: List[str]) -> str:
        return "\n".join(f"- {x}" for x in lines) if lines else ""

    return _bullets(anam), _bullets(it), _bullets(ex)
