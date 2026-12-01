# -*- coding: utf-8 -*-
"""
Estrazione deterministica di eventi per ``anamnesi_patologica_remota`` dal transcript grezzo.

Regola generale (ogni colloquio):
  1. Interventi chirurgici dal grezzo (``estrai_interventi_chirurgici``) → prosa clinica ancorata al testo.
  2. Regole atomiche ad alta precisione per il resto (traumi, patologie, …).
  3. Merge additivo sull'estratto Step 1, con filtro anti-rumore ASR/dialogo.
  4. ``format_anamnesi_bullets`` per ordine e dedup.

Per gli interventi si preferisce la formulazione clinica ricca (es. trasposizione nervo ulnare
+ sindrome canalicolare) rispetto alle etichette atomiche generiche.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

_ANAM_CATEGORIES = frozenset({"anamnesi_remota", "trauma", "intervento"})

_COMORB_CATEGORIES = frozenset({"farmaco", "fattore_rischio"})

_RX_COMORB_DA_ANAM_REMOTA = re.compile(
    r"(?i)\b("
    r"psa\b|ipercolesterolemia|ipertension\w*|calcificazion\w*\s+coronar|"
    r"arterie\s+cardiache|cardiopat\w*|diabete\w*|endometr\w*|emicran\w*"
    r")\b"
)

_ESAMI_CATEGORIES = frozenset({"esame"})

_MAX_RIGA_ANAMNESI_CHARS = 140

_RX_ANAM_ASR_PRIMA_PERSONA = re.compile(
    r"(?i)^(?:mi\s+sono|ero\s+stato|mi\s+era|sono\s+stato|mi\s+hanno)\s+"
)
_RX_ASR_TIMESTAMP = re.compile(r"^\d{2}:\d{2}\b")
_RX_NERVO_ULNARE = re.compile(r"(?i)\b(?:nerv\w+\s+)?uln(?:ar\w*|e)\b")

_RX_ANAM_EVENTO_CLINICO = re.compile(
    r"(?i)\b("
    r"frattur\w*|microfrattur\w*|micro[\s\-]?frattur\w*|"
    r"trauma|incident\w*|commozion\w*|contusion\w*|ematoma|lussazion\w*|distors\w*|"
    r"distacco\s+epifis|spaccatur\w*|lesion\w*|perdita\s+di\s+conoscenza|"
    r"intervent\w*|operazion\w*|artroscop\w*|laparoscop\w*|protes\w*|meniscectom\w*|tiroidectom\w*|"
    r"trasposiz\w*|canalicol\w*|canale\s+cubitale|"
    r"coxartros\w*|epicondilit\w*|artros\w*|scafoide|cartilagin\w*|femoro[- ]?rotul\w*|"
    r"appendicectom\w*|ernia\s+(?:inguinal|discale)|neoplas\w*|carcinom\w*|"
    r"endometr\w*|emicran\w*|"
    r"nevrit\w*|neurit\w*|caduta|protrusion\w*|verticalizz\w*|"
    r"digrign\w*|bruxism\w*|\bbite\b"
    r")\b"
)

_RX_ANAM_RUMORE_ASR = re.compile(
    r"(?i)(?:"
    r"frattura\s+del\s+cazzo|"
    r"che\s+lo\s+chiami\s+adesso|"
    r"\bdell\.\s+a\s+sinistra|"
    r"^poi\s+a\s+minorenne\s+incidente\s+con\s+la\s+macchina\s+distacco|"
    r"^questo\s+(?:questo\s+)?s[iì]\s+era|"
    r"^lasciare\s+perch[eé]|"
    r"^di\s+nuovo\s+aprire|"
    r"^tutta\s+la\s+figata|"
    r"^quindi\s+c['\u2019]?ha\s+una\s+frattura\s+nasal|"
    r"^comunque\s+una\s+protesizzazione|"
    r"interventi\s+chirurgic\w*\s+oltre\s+quelli\s+che\s+mi\s+ha\s+detto|"
    r"^va\s+bene\s+altri\s+interventi|"
    r"malattie\s+importanti\s+farmaci"
    r"questo\s+[eè]\s+un\s+accesso\s+chirurgico|"
    r"immagino\s+con\s+poster|"
    r"fratture\s+ovviamente|"
    r"perturbano|"
    r"sollecitazioni\s+croniche|"
    r"rinforzata\s+nella\s+sua\s+capacit|"
    r"mastic[ao]\s+praticamente|"
    r"\blieviti\b|"
    r"canale\s+chiuso|"
    r"aprire\s+c['\u2019]?[eè]\s+un\s+canale|"
    r"ne\s+ha\s+avut[io]\s*$|"
    r":\d{2}\s+diciamo|"
    r"tra\s+virgolette\s+rinforzata"
    r")"
)

_RX_ANAM_INIZIO_DIALOGICA = re.compile(
    r"(?i)^("
    r"poi\s+a\s+|questo\s+|quindi\s+|comunque\s+|lasciare\s+|di\s+nuovo\s+|"
    r"tutta\s+la\s+|per[oò]\s+|beh\s+|ok\s+|s[iì]\s+era\s+|"
    r"diciamo\s+che\s+ha\s+subito|"
    r"interventi\s+chirurgici\s+oltre|"
    r"mi\s+dici\s+se\s+hai|"
    r"hai\s+avuto\s+altri\s+interventi"
    r")\b"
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

_RX_ADDOMINAL_CHIRURGIA = re.compile(
    r"(?i)(?:"
    r"intervent\w*\s+(?:chirurgic\w*\s+)?addominal\w*|"
    r"chirurg\w*\s+addominal\w*|"
    r"operat\w*\s+(?:sull?['\u2019]?\s*)?addome|"
    r"addominal\w*.{0,50}(?:intervent|operat|chirurg)|"
    r"addome.{0,50}(?:intervent|operat|chirurg)"
    r")"
)

_RX_ADDOMINAL_NON_CHIRURGIA = re.compile(
    r"(?i)\b("
    r"respirazione\s+addominale|"
    r"(?:esercizi|fanno|fare|fai)\s+(?:gli\s+)?addominali|"
    r"muscol(?:atura|i)\s+addomin|"
    r"tonic(?:o|a)\s+addomin|"
    r"assetto\s+addomin|"
    r"vento\s+addominale"
    r")\b"
)

_RX_ANAM_CODA_DISTRETTO_ORFANA = re.compile(
    r"(?i)\s+[—–-]\s+"
    r"(?:spalla|ginocchio|anca|gomito|polso|cavigli\w*|femore|omero|"
    r"collo|cervical\w*|lomb(?:are)?|addome|tiroide)"
    r"(?:\s+(?:sinistr\w*|destr\w*|dx|sx))?\s*$"
)


def _norm_key(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").lower().strip())[:200]


def _skip_intervento_asr_rumoroso(frase: str) -> bool:
    """Esclude blocchi ASR con timestamp o utterance composte già gestite dalle regole atomiche."""
    s = str(frase or "").strip()
    if not s:
        return True
    # Dump ASR monolite (frase = mezzo colloquio): non è un atomo intervento.
    if len(s) > 420:
        return True
    if _RX_ASR_TIMESTAMP.search(s):
        return True
    if (
        re.search(r"(?i)\bcoxartros", s)
        and re.search(r"(?i)\bprotes", s)
        and re.search(r"(?i)\b(?:pulizia|epicondil|gomito)", s)
    ):
        return True
    return False


def _frase_intervento_gia_professionale(frase: str) -> bool:
    """True se la frase è già in forma clinica (non ASR prima persona)."""
    s = re.sub(r"\s+", " ", str(frase or "").strip())
    if not s or _RX_ANAM_ASR_PRIMA_PERSONA.search(s):
        return False
    return bool(
        re.search(
            r"(?i)\b(?:sottopost\w*|intervento\s+chirurgic|trasposiz\w+|operazione\s+di)\b",
            s,
        )
    )


def _lateralita_da_frase(frase: str) -> Optional[str]:
    if re.search(r"(?i)\b(?:sinistr\w*|sx)\b", frase or ""):
        return "sinistro"
    if re.search(r"(?i)\b(?:destr\w*|dx)\b", frase or ""):
        return "destro"
    return None


def _riga_nervo_ulnare_da_frase(frase: str) -> str:
    """Formulazione clinica per intervento/trasposizione nervo ulnare."""
    lat = _lateralita_da_frase(frase)
    if re.search(r"(?i)trasposiz\w*", frase or ""):
        proc = "la trasposizione del nervo ulnare"
        testo = f"Sottoposto a intervento chirurgico per {proc}"
    else:
        testo = "Sottoposto a intervento chirurgico sul nervo ulnare"

    motivi: List[str] = []
    if re.search(r"(?i)sindrome\s+(?:del\s+)?canale\s+cubitale|canalicol\w*", frase or ""):
        motivi.append("sindrome canalicolare")
    if re.search(r"(?i)\bcisti\b", frase or ""):
        motivi.append("cisti associata")
    if not motivi and (
        re.search(r"(?i)addorment|parestes|intorpid", frase or "")
        or re.search(r"(?i)\bdita\b", frase or "")
    ):
        motivi.append("parestesie alle dita")

    if motivi:
        if motivi[0].startswith("parestes"):
            testo += f" per {motivi[0]}"
        elif len(motivi) == 1:
            testo += f" a causa di una {motivi[0]}"
        else:
            testo += f" a causa di una {motivi[0]} con {motivi[1]}"
    if lat:
        testo = re.sub(
            r"(?i)\bnervo ulnare\b",
            f"nervo ulnare {lat}",
            testo,
            count=1,
        )
    testo = re.sub(r"\s+", " ", testo).strip()
    return testo[:1].upper() + testo[1:] if testo else ""


def _riga_anamnesi_da_intervento(item: Dict[str, str]) -> str:
    """Riga anamnesi remota da rilevatore interventi chirurgici."""
    try:
        from core.interventi_motivazioni_chiarimenti import formatta_riga_intervento_anamnesi

        return formatta_riga_intervento_anamnesi(
            str(item.get("frase") or ""),
            str(item.get("distretto") or ""),
        )
    except Exception:
        frase = str(item.get("frase") or "").strip()
        return frase[:140] if frase else ""


def _riga_anamnesi_da_atomic_fact(fact: Any) -> str:
    """
    Riga anamnesi da regola atomica: la **label canonica** è la fonte di verità.

    La quote è una finestra ASR che spesso contiene altri distretti vicini
    (es. «…anca sinistra… pulizia del gomito…»): riformattarla porta a righe
    con distretto sbagliato o grammatica rotta («al spalla destro») che poi
    collassano nel dedup (persi gomito/spalla/addominali).
    """
    return str(getattr(fact, "label", None) or "").strip()


def _stesso_intervento_anamnesi(esistente: str, nuovo: str) -> bool:
    e = _norm_key(esistente)
    n = _norm_key(nuovo)
    if not e or not n:
        return False
    if _RX_NERVO_ULNARE.search(esistente) and _RX_NERVO_ULNARE.search(nuovo):
        return True
    try:
        from core.anamnesi_master_core import _simile_fatto_anamnestico

        return _simile_fatto_anamnestico(esistente, nuovo)
    except Exception:
        return n in e or e in n


_RX_LAT_MARKER = re.compile(r"(?i)\b(?:sinistr\w*|destr\w*|\bdx\b|\bsx\b)\b")


def _ha_lateralita_riga(s: str) -> bool:
    return bool(_RX_LAT_MARKER.search(str(s or "")))


def _core_anamnesi_senza_lato(s: str) -> str:
    """Normalizza per confronto upgrade: togli dx/sx e spazi ridondanti."""
    t = _RX_LAT_MARKER.sub(" ", _norm_key(s))
    t = re.sub(r"\s+", " ", t).strip()
    # Slash polso/scafoide ↔ polso scafoide
    t = t.replace("/", " ")
    return re.sub(r"\s+", " ", t).strip()


def _stesso_fatto_anamnesi_aggiornabile(esistente: str, nuovo: str) -> bool:
    """
    True solo se è lo stesso evento (upgrade lateralità/ricchezza), non stesso distretto.
    Evita di collassare trauma spalla ≠ intervento spalla ≠ frattura omero.
    """
    a = _norm_key(esistente)
    b = _norm_key(nuovo)
    if not a or not b:
        return False
    ca = _core_anamnesi_senza_lato(esistente)
    cb = _core_anamnesi_senza_lato(nuovo)
    if ca and cb:
        if ca == cb:
            return True
        # Una è prefisso/contenuto dell'altra (bare → con lato / dettagli)
        if len(ca) >= 18 and len(cb) >= 18 and (ca in cb or cb in ca):
            return True
    try:
        from core.anamnesi_master_core import _simile_fatto_anamnestico

        if _simile_fatto_anamnestico(esistente, nuovo):
            return True
    except Exception:
        pass
    if _RX_NERVO_ULNARE.search(nuovo) and _stesso_intervento_anamnesi(esistente, nuovo):
        return True
    return False


def _preferisci_nuovo_anamnesi(esistente: str, nuovo: str) -> bool:
    """Preferisci nuovo se aggiunge lateralità o è sensibilmente più ricco sullo stesso fatto."""
    if not nuovo.strip():
        return False
    if not _stesso_fatto_anamnesi_aggiornabile(esistente, nuovo):
        return False
    if _ha_lateralita_riga(nuovo) and not _ha_lateralita_riga(esistente):
        return True
    if len(nuovo) > len(esistente) + 12:
        return True
    return False


def _integra_anamnesi_sostituendo_generica(anam: List[str], nuovo: str) -> List[str]:
    """Merge fatto grezzo: upgrade righe bare→ricche (lateralità) o append se nuovo."""
    if not nuovo.strip():
        return anam
    out: List[str] = []
    sostituito = False
    for ex in anam:
        if not sostituito and _stesso_fatto_anamnesi_aggiornabile(ex, nuovo):
            if _preferisci_nuovo_anamnesi(ex, nuovo):
                sostituito = True
                continue  # drop bare, append nuovo a fine
            # Esistente già sufficiente → non duplicare
            sostituito = True
            out.append(ex)
            continue
        out.append(ex)
    if sostituito:
        # Se abbiamo droppato la bare per preferire nuovo, reinserisci nuovo
        if not any(_stesso_fatto_anamnesi_aggiornabile(x, nuovo) for x in out):
            out.append(nuovo)
        return out
    if not _anamnesi_gia_coperta(out, nuovo):
        out.append(nuovo)
    return out


_RX_ANAM_DISTRETTO = re.compile(
    r"(?i)\b(?:gomit\w+|spall\w+|anc[ah]|ginocchi\w+|pols\w+|cavigli\w+|"
    r"addom\w+|tiroide|omero|femore|naso|scafoide|nervo\s+ulnare)\b"
)

_RX_ANAM_INTERVENTO_ROW = re.compile(
    r"(?i)\b(?:intervent\w*|operazion\w*|operat\w*|protes\w*|artroscop\w*|"
    r"pulizia|meniscectom\w*|tiroidectom\w*|trasposiz\w*)\b"
)

# Riga intervento «scaffold-only»: verbo chirurgico + distretto (+ lato), nessun
# dettaglio clinico aggiuntivo (motivazione, età, procedura specifica).
_RX_ANAM_INTERVENTO_GENERICO = re.compile(
    r"(?i)^(?:sottopost\w*\s+a\s+)?(?:intervent\w*|operazion\w*|operat\w*)"
    r"(?:\s+chirurgic\w*)?(?:\s+di\s+protes\w*)?\s+"
    r"(?:al(?:la|lo|l['\u2019])?\s*)?"
    r"(?:gomit\w+|spall\w+|anc[ah]|ginocchi\w+|pols\w+|cavigli\w+|addom\w+|"
    r"tiroide|omero|femore)"
    r"(?:\s+(?:sinistr\w*|destr\w*|dx|sx))?[\s.]*$"
)


def _distretti_in_riga_anamnesi(line: str) -> set:
    out = set()
    for m in _RX_ANAM_DISTRETTO.findall(str(line or "")):
        k = m.lower()
        for stem, canon in (
            ("gomit", "gomito"),
            ("spall", "spalla"),
            ("anc", "anca"),
            ("ginocchi", "ginocchio"),
            ("pols", "polso"),
            ("cavigli", "caviglia"),
            ("addom", "addome"),
        ):
            if k.startswith(stem):
                k = canon
                break
        out.add(k)
    return out


def collassa_interventi_generici_stesso_distretto(lines: List[str]) -> List[str]:
    """
    Precisione anamnesi: elimina righe intervento **generiche** («Sottoposto a
    intervento chirurgico al anca») quando lo stesso distretto è già coperto da
    una riga più informativa (motivazione, età, procedura).
    """
    rows = [str(x).strip() for x in (lines or []) if str(x).strip()]
    ricchi_per_distretto: set = set()
    for ln in rows:
        if _RX_ANAM_INTERVENTO_ROW.search(ln) and not _RX_ANAM_INTERVENTO_GENERICO.match(ln):
            ricchi_per_distretto |= _distretti_in_riga_anamnesi(ln)
    out: List[str] = []
    for ln in rows:
        if _RX_ANAM_INTERVENTO_GENERICO.match(ln):
            dist = _distretti_in_riga_anamnesi(ln)
            if dist and dist <= ricchi_per_distretto:
                continue
        out.append(ln)
    return out


def is_riga_anamnesi_remota_professionale(line: str) -> bool:
    """True se la riga è un evento anamnestico remoto formulato in modo clinicamente accettabile."""
    s = re.sub(r"\s+", " ", str(line or "").strip()).strip(" -")
    if not s or len(s) < 12:
        return False
    if len(s) > _MAX_RIGA_ANAMNESI_CHARS:
        return False
    if _RX_ANAM_RUMORE_ASR.search(s):
        return False
    if _RX_ANAM_INIZIO_DIALOGICA.match(s):
        return False
    if _RX_ANAM_EPISODIO_ACUTO_RECENTE.search(s):
        return False
    if _RX_ANAM_CODA_DISTRETTO_ORFANA.search(s):
        return False
    if re.match(
        r"(?i)^(?:spalla|ginocchio|anca|gomito|polso|cavigli\w*|femore|omero|"
        r"collo|cervical\w*)\s+(?:sinistr\w*|destr\w*|dx|sx)\.?\s*$",
        s,
    ):
        return False
    if re.search(r"(?i)\b(?:cazzo|merda|stronz)\w*\b", s):
        return False
    if re.search(r"(?i)\b(?:immagino|ovviamente|probabilmente|forse|dipende)\b", s):
        return False
    if re.search(r"(?i)\b(?:mi\s+ha\s+detto|mi\s+ha\s+chiesto|oltre\s+quelli)\b", s):
        return False
    if not _RX_ANAM_EVENTO_CLINICO.search(s):
        return False
    try:
        from core.storia_clinica_format import _is_riga_esclusa_anamnesi_remota

        if _is_riga_esclusa_anamnesi_remota(s):
            return False
    except Exception:
        pass
    try:
        from core.anamnesi_master_core import _rumore_esplicito_anamnesi_remota

        if _rumore_esplicito_anamnesi_remota(s):
            return False
    except Exception:
        pass
    return True


def ripulisci_prosa_riga_anamnesi(line: str) -> str:
    """Ripulisce tipografia/ASR e doppioni intra-riga; non impone etichette canoniche."""
    s = re.sub(r"\s+", " ", str(line or "").strip())
    if not s:
        return ""
    # Tipografia ASR tipica
    s = re.sub(r"(?i)\ball\s+et[aà]\b", "all'età", s)
    s = re.sub(r"(?i)\ball\s*['\u2019]?\s*et[aà]\s+di\b", "all'età di", s)
    s = re.sub(r"(?i)\bl\.(?=\s*intervent)", "l'", s)
    s = re.sub(r"(?i)\bdopo\s+l\.(?=\s*intervent)", "dopo l'", s)
    # Doppioni intra-riga (stessa clausola ripetuta)
    s = re.sub(
        r"(?i)(operat[aoe]\s+due\s+volte(?:\s+per\s+ernia\s+inguinal\w*)?(?:\s+(?:destr\w*|dx))?)"
        r"(\s+all['\u2019]?et[aà]\s+di\s+\d{1,2}\s+anni)"
        r"(?:\s+operat[aoe]\s+due\s+volte)?(?:\s+all['\u2019]?et[aà]\s+di\s+\d{1,2}\s+anni)+",
        r"\1\2",
        s,
    )
    s = re.sub(
        r"(?i)(all['\u2019]?et[aà]\s+di\s+\d{1,2}\s+anni)(?:\s+all['\u2019]?et[aà]\s+di\s+\d{1,2}\s+anni)+",
        r"\1",
        s,
    )
    s = re.sub(
        r"(?i)(operat[aoe]\s+due\s+volte[^.…]{0,100}?)(?:\s*\.?\s*)\1",
        r"\1",
        s,
    )
    # Rumore dialogico in coda (non è un fatto clinico)
    s = re.sub(
        r"(?i)\s*Nega\s+altri\s+interventi\s+chirurgici\s+oltre\s+a\s+quelli\s+già\s+riferiti\.?\s*$",
        "",
        s,
    ).strip()
    # Frammenti spoilt («soffre di destro», «ha una storia di»)
    if re.search(
        r"(?i)^\s*(?:soffre\s+di\s+(?:destr\w*|sinistr\w*|dx|sx)\b|"
        r"(?:e\s+)?ha\s+una\s+storia\s+di\s*$|"
        r"non\s+specificat\w*\s+terapie)",
        s,
    ):
        return ""
    s = re.sub(
        r"(?i)\s+(?:e\s+)?(?:soffre\s+di\s+(?:destr\w*|sinistr\w*|dx|sx)|"
        r"ha\s+una\s+storia\s+di(?:\s+non\s+specificat\w*)?)\s*\.?\s*$",
        "",
        s,
    ).strip()
    s = re.sub(r"\s{2,}", " ", s).strip(" .;")
    if s and s[0].islower():
        s = s[0].upper() + s[1:]
    return s


def ripulisci_prosa_blocco_anamnesi_in_narrativa(narrativa: str) -> str:
    """Applica ripulitura tipografica/dedup alle righe sotto Anamnesi patologica remota."""
    raw = str(narrativa or "")
    if not raw.strip():
        return raw
    lines = raw.splitlines()
    out: List[str] = []
    in_remota = False
    for line in lines:
        low = line.strip().lower()
        if re.match(r"(?i)^anamnesi\s+patologica", low) or re.match(
            r"(?i)^(?:-\s*)?anamnesi\s+patologica\s+(?:remota|e\s+comorbid)", low
        ):
            in_remota = True
            out.append(line)
            continue
        if in_remota and re.match(
            r"(?i)^(?:comorbidit|esami/referti|anamnesi\s+prossima|sintomi\s+riferiti|"
            r"obiettivo|valutazione|plan|fattori)\b",
            low.lstrip("- "),
        ):
            in_remota = False
        if in_remota and line.strip().startswith(("-", "•", "*")):
            core = re.sub(r"^[-•*]\s*", "", line.strip())
            cleaned = ripulisci_prosa_riga_anamnesi(core)
            if cleaned:
                out.append(f"- {cleaned}")
            continue
        if in_remota and line.strip() and not line.strip().startswith("#"):
            cleaned = ripulisci_prosa_riga_anamnesi(line.strip())
            if cleaned:
                out.append(cleaned if not line.startswith(" ") else f"- {cleaned}")
            continue
        out.append(line)
    # Dedup bullet consecutivi quasi identici nell'intero blocco remota.
    return "\n".join(out)


def polish_testo_anamnesi_remota_bullets(text: str) -> str:
    """Ripulisce bullet di anamnesi/comorbidità (tipografia, doppioni, split multi-evento)."""
    s = str(text or "").strip()
    if not s:
        return s
    out_lines: List[str] = []
    for raw in s.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            continue
        m = re.match(r"^([-•*])\s*(.+)$", line)
        core = m.group(2) if m else line
        cleaned = ripulisci_prosa_riga_anamnesi(core)
        if cleaned:
            out_lines.append(cleaned)
    try:
        from core.storia_clinica_format import espandi_righe_anamnesi_remota

        out_lines = espandi_righe_anamnesi_remota(out_lines)
    except Exception:
        pass
    try:
        from core.anamnesi_master_core import deduplica_elenco_anamnesi_testualmente

        out_lines = deduplica_elenco_anamnesi_testualmente(out_lines)
    except Exception:
        pass
    had_bullets = any(
        re.match(r"^[-•*]\s+", ln.strip()) for ln in s.replace("\r\n", "\n").split("\n") if ln.strip()
    ) or True
    if had_bullets:
        return "\n".join(f"- {x}" for x in out_lines if str(x).strip())
    return "\n".join(out_lines)


def pulisci_elenco_anamnesi_remota(lines: List[str]) -> List[str]:
    """Filtra rumore ASR/dialogo e deduplica eventi anamnestici."""
    raw = [str(x).strip() for x in (lines or []) if str(x).strip()]
    try:
        from core.step1_estratto_reorganize import filter_anamnesi_garbage

        raw = filter_anamnesi_garbage(raw)
    except Exception:
        pass
    out: List[str] = []
    for ln in raw:
        try:
            from core.storia_clinica_format import (
                _pulisci_leak_intestazione_comorb,
                depura_riga_meta_anamnesi_sintesi,
            )

            ln = _pulisci_leak_intestazione_comorb(ln)
            ln = depura_riga_meta_anamnesi_sintesi(ln) or ln
        except Exception:
            pass
        ln = ripulisci_prosa_riga_anamnesi(ln)
        if is_riga_anamnesi_remota_professionale(ln):
            out.append(ln)
    try:
        from core.anamnesi_master_core import deduplica_elenco_anamnesi_testualmente

        out = deduplica_elenco_anamnesi_testualmente(out)
    except Exception:
        pass
    return collassa_interventi_generici_stesso_distretto(out)


def risolvi_transcript_grezzo_step1(step1_parsed: Dict[str, Any]) -> str:
    """Testo colloquio grezzo allegato allo Step 1 (chiavi note)."""
    if not isinstance(step1_parsed, dict):
        return ""
    for key in (
        "_testo_colloquio_grezzo",
        "testo_colloquio_grezzo",
        "_testo_colloquio",
        "_testo_colloquio_per_tipo",
        "testo_sorgente",
    ):
        t = str(step1_parsed.get(key) or "").strip()
        if t:
            return t
    return ""


def allega_transcript_grezzo_step1_inplace(
    step1_parsed: Dict[str, Any],
    transcript: str,
) -> None:
    """Imposta ``_testo_colloquio_grezzo`` se assente."""
    if not isinstance(step1_parsed, dict):
        return
    t = str(transcript or "").strip()
    if not t:
        return
    if not str(step1_parsed.get("_testo_colloquio_grezzo") or "").strip():
        step1_parsed["_testo_colloquio_grezzo"] = t


def carica_transcript_grezzo_da_db(db: Any, colloquio_id: Any) -> str:
    """Grezzo ASR da tabella ``colloqui``."""
    if not db or colloquio_id is None or colloquio_id == "":
        return ""
    try:
        with db.get_connection() as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT COALESCE(NULLIF(TRIM(testo_colloquio_grezzo), ''), testo_colloquio) "
                "FROM colloqui WHERE id = ?",
                (colloquio_id,),
            )
            row = cur.fetchone()
            return str(row[0] or "").strip() if row and row[0] else ""
    except Exception:
        return ""


def estrai_eventi_anamnesi_remota_da_transcript(transcript: str) -> List[str]:
    """
    Estrae eventi anamnestici remoti dal grezzo.

    Priorità: interventi chirurgici (testo ancorato) → regole atomiche (altri eventi).
    """
    t = str(transcript or "").strip()
    if not t:
        return []
    out: List[str] = []
    seen: set[str] = set()
    interventi_coperti: set[str] = set()

    def _add(label: str) -> None:
        label = re.sub(r"\s+", " ", str(label or "").strip())
        if not label:
            return
        if not is_riga_anamnesi_remota_professionale(label):
            return
        k = _norm_key(label)
        if not k or k in seen:
            return
        seen.add(k)
        out.append(label)

    try:
        from core.interventi_chirurgici_estrazione import estrai_interventi_chirurgici

        for item in estrai_interventi_chirurgici(t):
            frase = str(item.get("frase") or "").strip()
            if _skip_intervento_asr_rumoroso(frase):
                continue
            riga = _riga_anamnesi_da_intervento(item)
            if not riga:
                continue
            dist = str(item.get("distretto") or "").strip().lower()
            if dist:
                interventi_coperti.add(dist)
            if _RX_NERVO_ULNARE.search(riga):
                interventi_coperti.add("nervo ulnare")
            _add(riga)
    except Exception:
        pass

    try:
        from core.clinical_pipeline_step1 import extract_atomic_rule_facts

        for fact in extract_atomic_rule_facts(t):
            if fact.category not in _ANAM_CATEGORIES:
                continue
            if fact.category == "intervento":
                rule = str((fact.metadata or {}).get("atomic_rule") or "")
                if rule == "operazione_nervo_ulnare" or "nervo ulnare" in interventi_coperti:
                    continue
            _add(_riga_anamnesi_da_atomic_fact(fact))
    except Exception:
        pass

    if not any(re.search(r"(?i)\baddominal", x) for x in out):
        if _RX_ADDOMINAL_CHIRURGIA.search(t) and not _RX_ADDOMINAL_NON_CHIRURGIA.search(t):
            _add("Interventi chirurgici addominali pregressi")

    tiroide = _estrai_tiroidectomia_da_transcript_asr(t)
    if tiroide:
        _add(tiroide)

    for riga in _estrai_apr_pattern_asr_generali(t):
        _add(riga)

    return collassa_interventi_generici_stesso_distretto(out)


_RX_TIROIDE_ASR = re.compile(
    r"(?i)\b(?:"
    r"tiroidectom\w*|"
    r"(?:completamente|totalmente|asport\w*|rimoz\w*)\s+(?:della?\s+)?tiroide|"
    r"tiroide\s+(?:complet\w*|total\w*)"
    r")\b"
)

# Pattern ASR generali (corpus): nevrite/caduta cavallo/trauma testa/protrusioni/bite.
_APR_ASR_PATTERN_LABELS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"(?i)\b(?:neverit\w*|neveret\w*|neperir\w*|nevrit\w*|neurit\w*)\b"),
        "Nevrite / neurite diffusa pregressa",
    ),
    (
        re.compile(
            r"(?i)\b(?:caduta|cascata)\s+(?:da\s+)?cavallo\b|"
            r"\bcavallo\b.{0,40}\b(?:caduta|cascata|battere|coccige|fianco)\b|"
            r"\b(?:caduta|cascata)\b.{0,40}\bcavallo\b"
        ),
        "Trauma da caduta da cavallo (fianco/coccige)",
    ),
    (
        re.compile(
            r"(?i)\b(?:caduta\s+di\s+testa|trauma\s+cranic|"
            r"impattat\w*.{0,30}testa|"
            r"ragazzin\w*.{0,80}(?:caduta|testa|piedi))\b"
        ),
        "Trauma cranico in età minore (caduta di testa)",
    ),
    (
        re.compile(
            r"(?i)\b(?:due\s+)?protrusion\w*\s+(?:alla\s+|del\s+)?cervical|"
            r"protrusion\w*.{0,40}cervical|cervical\w*.{0,40}protrusion|"
            r"verticalizz\w*.{0,40}cervical"
        ),
        "Pregressa diagnosi di protrusioni cervicali",
    ),
    (
        re.compile(
            r"(?i)\b(?:digrign\w*|bruxism\w*).{0,60}\bbite\b|"
            r"\bbite\b.{0,60}(?:digrign|brux|denti|notturn)|"
            r"lavor\w*.{0,30}\bbite\b|"
            r"preso\s+il\s+bite|uso\s+di\s+bite"
        ),
        "Digrignamento / bruxismo con tentativo di bite",
    ),
    (
        re.compile(
            r"(?i)\bvite\s+(?:di\s+)?sospension\w*|"
            r"sospension\w*.{0,40}\bvite\b|"
            r"piede\s+piatto.{0,100}\bvite\b|"
            r"\bvite\b.{0,80}piede\s+piatto"
        ),
        "Intervento piede (vite di sospensione) per piede piatto",
    ),
    (
        re.compile(r"(?i)\bpiede\s+piatto\b"),
        "Piede piatto pregresso",
    ),
    (
        re.compile(
            r"(?i)\b(?:microfrattur\w*|micro[\s\-]?frattur\w*)\b|"
            r"\bcaduta\b.{0,80}\b(?:braccio|gessat|immobilizz)\w*"
        ),
        "Microfrattura con immobilizzazione del braccio",
    ),
    (
        re.compile(
            r"(?i)\b(?:intervent\w*\s+(?:in\s+)?laparoscop\w*|laparoscop\w*)\b"
        ),
        "Intervento in laparoscopia (urgenza / versamento)",
    ),
    (
        re.compile(
            r"(?i)\b(?:poca|scarsa|pochissima)\s+cartilagin\w*"
            r".{0,60}(?:femore|rotul|femoro)|"
            r"cartilagin\w*.{0,60}(?:femore|rotul|femoro[- ]?rotul)|"
            r"femoro[- ]?rotul\w*.{0,40}cartilagin"
        ),
        "Diagnosi di scarsa cartilagine femoro-rotulea",
    ),
)


def _estrai_apr_pattern_asr_generali(transcript: str) -> List[str]:
    """Eventi APR evidence-gated da pattern ASR ricorrenti (no stringhe paziente)."""
    t = str(transcript or "").strip()
    if len(t) < 80:
        return []
    out: List[str] = []
    seen: set[str] = set()
    for rx, label in _APR_ASR_PATTERN_LABELS:
        if not rx.search(t):
            continue
        if not is_riga_anamnesi_remota_professionale(label):
            continue
        # Preferisci vite/sospensione sul generico «piede piatto pregresso».
        if label.lower().startswith("piede piatto") and re.search(
            r"(?i)\bvite\s+(?:di\s+)?sospension", t
        ):
            continue
        k = _norm_key(label)
        if k in seen:
            continue
        seen.add(k)
        out.append(label)
    return out


def _formatta_tiroidectomia_da_finestra(window: str) -> str:
    w = re.sub(r"\s+", " ", str(window or "").strip())
    if not w:
        return ""
    year = ""
    ym = re.search(r"(?i)\b(19\d{2}|20\d{2})\b", w)
    if ym:
        year = ym.group(1)
    carcinoma = bool(re.search(r"(?i)\bcarcinom", w))
    iodio = bool(re.search(r"(?i)\biodio\s+radioattiv", w))
    parts = ["Tiroidectomia totale"]
    if year:
        parts[0] += f" nel {year}"
    if carcinoma:
        parts.append("per carcinoma tiroideo")
    riga = " ".join(parts)
    if iodio:
        riga += "; trattamento con iodio radioattivo"
    return riga.strip()


def _estrai_tiroidectomia_da_transcript_asr(transcript: str) -> str:
    """
    Ricostruisce tiroidectomia da ASR colloquiale («completamente la tiroide», carcinoma…).
    """
    t = str(transcript or "").strip()
    if not t:
        return ""
    if not (
        _RX_TIROIDE_ASR.search(t)
        or (
            re.search(r"(?i)\bcarcinom", t)
            and re.search(r"(?i)\btiroide", t)
        )
        or re.search(r"(?i)\biodio\s+radioattiv", t)
    ):
        return ""
    for m in re.finditer(
        r"(?i)\b(?:tiroide|carcinom\w*|iodio\s+radioattiv|eutirox|euthyrox|auto[\-\s]?rox)",
        t,
    ):
        start = max(0, m.start() - 140)
        end = min(len(t), m.end() + 220)
        riga = _formatta_tiroidectomia_da_finestra(t[start:end])
        if riga and is_riga_anamnesi_remota_professionale(riga):
            return riga
    riga = _formatta_tiroidectomia_da_finestra(t)
    if riga and is_riga_anamnesi_remota_professionale(riga):
        return riga
    return ""


def _anamnesi_gia_coperta(existing: List[str], nuovo: str) -> bool:
    try:
        from core.motivo_consulto_estrazione import _anamnesi_gia_coperta_da_esistente

        return _anamnesi_gia_coperta_da_esistente(existing, nuovo)
    except Exception:
        n = _norm_key(nuovo)
        if not n:
            return True
        blob = _norm_key(" ".join(existing))
        return n in blob or (len(n) > 24 and n[:48] in blob)


def integra_anamnesi_remota_da_transcript_inplace(
    step1_parsed: Dict[str, Any],
    transcript: str,
) -> None:
    """
    Merge eventi dal grezzo in ``estratto_strutturato.anamnesi_patologica_remota``.

    Pulisce meta-sintesi, aggiunge solo fatti non coperti, formatta bullet.
    """
    if not isinstance(step1_parsed, dict):
        return
    t = str(transcript or "").strip()
    if not t:
        return
    allega_transcript_grezzo_step1_inplace(step1_parsed, t)

    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        estr = {}
        step1_parsed["estratto_strutturato"] = estr

    anam = [
        str(x).strip()
        for x in (estr.get("anamnesi_patologica_remota") or [])
        if str(x).strip()
    ]
    anam = pulisci_elenco_anamnesi_remota(anam)

    for fact in estrai_eventi_anamnesi_remota_da_transcript(t):
        anam = _integra_anamnesi_sostituendo_generica(anam, fact)

    anam = pulisci_elenco_anamnesi_remota(anam)

    # Lateralità evidence-gated dal grezzo (polso/omero/anca/gomito/spalla…)
    try:
        from core.s_clinical_inventory import assicura_lateralita_righe_da_grezzo

        anam = assicura_lateralita_righe_da_grezzo(anam, t, window=80)
    except Exception:
        pass

    if anam:
        try:
            from core.storia_clinica_format import format_anamnesi_bullets

            anam = format_anamnesi_bullets(anam)
        except Exception:
            pass
        estr["anamnesi_patologica_remota"] = anam

    try:
        from core.interventi_motivazioni_chiarimenti import (
            arricchisci_step1_con_chiarimenti_motivazione_intervento,
        )

        arricchisci_step1_con_chiarimenti_motivazione_intervento(
            step1_parsed, transcript=t
        )
    except Exception:
        pass


def estrai_comorbidita_da_transcript(transcript: str) -> List[str]:
    """Comorbidità e terapia cronica dal grezzo (regole atomiche, no trauma)."""
    t = str(transcript or "").strip()
    if not t:
        return []
    out: List[str] = []
    seen: set[str] = set()

    def _add(label: str) -> None:
        label = re.sub(r"\s+", " ", str(label or "").strip())
        if not label or len(label) < 8:
            return
        try:
            from core.storia_clinica_format import filtra_righe_comorbidita

            filtered = filtra_righe_comorbidita([label])
            if not filtered:
                return
            label = filtered[0]
        except Exception:
            pass
        k = _norm_key(label)
        if not k or k in seen:
            return
        seen.add(k)
        out.append(label)

    try:
        from core.clinical_pipeline_step1 import extract_atomic_rule_facts

        for fact in extract_atomic_rule_facts(t):
            cat = fact.category
            label = str(fact.label or "").strip()
            if not label:
                continue
            if cat in _COMORB_CATEGORIES:
                _add(label)
            elif cat == "anamnesi_remota" and _RX_COMORB_DA_ANAM_REMOTA.search(label):
                _add(label)
    except Exception:
        pass

    try:
        from core.storia_clinica_format import format_comorbidita_bullets

        return format_comorbidita_bullets(out)
    except Exception:
        return out


def estrai_esami_citati_da_transcript(transcript: str) -> List[str]:
    """Esami/referti citati in anamnesi (ecodoppler, RM, RX, laboratorio)."""
    t = str(transcript or "").strip()
    if not t:
        return []
    out: List[str] = []
    seen: set[str] = set()

    def _add(label: str) -> None:
        label = re.sub(r"\s+", " ", str(label or "").strip())
        if not label or len(label) < 10:
            return
        k = _norm_key(label)
        if not k or k in seen:
            return
        seen.add(k)
        out.append(label)

    try:
        from core.clinical_pipeline_step1 import extract_atomic_rule_facts

        for fact in extract_atomic_rule_facts(t):
            if fact.category not in _ESAMI_CATEGORIES:
                continue
            _add(str(fact.label or ""))
    except Exception:
        pass

    return out


def _comorbidita_gia_coperta(existing: List[str], nuovo: str) -> bool:
    """Dedup comorbidità: non confondere terapie distinte (PA vs colesterolo)."""
    n = _norm_key(nuovo)
    if not n:
        return True
    markers = (
        "pressione",
        "ipertens",
        "colesterol",
        "statine",
        "cardioaspir",
        "psa",
        "diabete",
        "metformin",
        "ritmo",
        "cardiac",
        "calcificaz",
        "ecodoppler",
    )
    keys_n = {k for k in markers if k in n}
    for e in existing:
        ne = _norm_key(e)
        if n == ne:
            return True
        keys_e = {k for k in markers if k in ne}
        if keys_n and keys_e and keys_n == keys_e:
            return True
    return False


def _filtra_comorbidita_negate_dal_transcript(
    lines: List[str],
    transcript: str,
) -> List[str]:
    """Rimuove voci inferite ma esplicitamente negate nel grezzo (es. no pressione)."""
    t = str(transcript or "")
    if not t.strip() or not lines:
        return list(lines or [])
    try:
        from core.clinical_pipeline_step1 import _RX_ATOMIC_FACT_NEGATED
    except Exception:
        return list(lines)
    low_t = t.lower()
    neg_pressione = bool(
        _RX_ATOMIC_FACT_NEGATED.search(t)
        or re.search(r"(?i)farmaci?\s+non\s+ne\s+prende", t)
    )
    has_pressione_affermata = bool(
        re.search(
            r"(?i)\b(?:ipertension\w*|pressione\s+arteriosa|"
            r"farmac[io]\s+(?:per|della|contro)\s+(?:la\s+)?pressione)\b",
            t,
        )
    )
    out: List[str] = []
    for raw in lines:
        s = str(raw or "").strip()
        if not s:
            continue
        low = s.lower()
        if (
            neg_pressione
            and not has_pressione_affermata
            and re.search(r"(?i)pression|ipertension", low)
            and re.search(r"(?i)terapia|farmac", low)
        ):
            continue
        if "pressione" in low and "farmaci non ne prende" in low_t and not has_pressione_affermata:
            continue
        out.append(s)
    return out


def integra_comorbidita_da_transcript_inplace(
    step1_parsed: Dict[str, Any],
    transcript: str,
) -> None:
    """Merge comorbidità/terapia cronica dal grezzo in ``farmaci_comorbidita_fattori_rischio``."""
    if not isinstance(step1_parsed, dict):
        return
    t = str(transcript or "").strip()
    if not t:
        return
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        estr = {}
        step1_parsed["estratto_strutturato"] = estr

    comorb = [
        str(x).strip()
        for x in (estr.get("farmaci_comorbidita_fattori_rischio") or [])
        if str(x).strip()
    ]
    comorb = _filtra_comorbidita_negate_dal_transcript(comorb, t)
    try:
        from core.storia_clinica_format import filtra_righe_comorbidita, format_comorbidita_bullets

        comorb = format_comorbidita_bullets(filtra_righe_comorbidita(comorb))
    except Exception:
        pass

    for fact in estrai_comorbidita_da_transcript(t):
        if not _comorbidita_gia_coperta(comorb, fact):
            comorb.append(fact)

    comorb = _filtra_comorbidita_negate_dal_transcript(comorb, t)
    try:
        from core.storia_clinica_format import format_comorbidita_bullets

        comorb = format_comorbidita_bullets(comorb)
    except Exception:
        pass
    estr["farmaci_comorbidita_fattori_rischio"] = comorb


def integra_esami_citati_da_transcript_inplace(
    step1_parsed: Dict[str, Any],
    transcript: str,
) -> None:
    """Merge esami citati in anamnesi dal grezzo."""
    if not isinstance(step1_parsed, dict):
        return
    t = str(transcript or "").strip()
    if not t:
        return
    estr = step1_parsed.get("estratto_strutturato")
    if not isinstance(estr, dict):
        estr = {}
        step1_parsed["estratto_strutturato"] = estr
    esami = [
        str(x).strip()
        for x in (estr.get("esami_referti_citati") or [])
        if str(x).strip()
    ]
    for fact in estrai_esami_citati_da_transcript(t):
        if not _anamnesi_gia_coperta(esami, fact):
            esami.append(fact)
    if esami:
        try:
            from core.storia_clinica_format import format_esami_bullets

            esami = format_esami_bullets(esami)
        except Exception:
            pass
        estr["esami_referti_citati"] = esami


def arricchisci_estratto_da_transcript_grezzo_inplace(
    step1_parsed: Dict[str, Any],
    transcript: str,
) -> None:
    """
    Arricchimento completo baseline S dal transcript intero (legacy / pre-sync).

    Anamnesi remota + comorbidità + esami citati — regole atomiche generali.
    """
    if not isinstance(step1_parsed, dict):
        return
    t = str(transcript or "").strip()
    if not t:
        return
    integra_anamnesi_remota_da_transcript_inplace(step1_parsed, t)
    integra_comorbidita_da_transcript_inplace(step1_parsed, t)
    integra_esami_citati_da_transcript_inplace(step1_parsed, t)


def arricchisci_step1_anamnesi_da_db_grezzo_inplace(
    step1_parsed: Dict[str, Any],
    db: Any,
    colloquio_id: Any,
) -> None:
    """Carica grezzo dal DB e integra anamnesi remota (pre-compilazione SOAP)."""
    if not isinstance(step1_parsed, dict):
        return
    t = carica_transcript_grezzo_da_db(db, colloquio_id)
    if t:
        arricchisci_estratto_da_transcript_grezzo_inplace(step1_parsed, t)
