# -*- coding: utf-8 -*-
"""
Catalogo e auto-compilazione della scheda Prescrizione fisioterapica (SOAP Plan).

Mappa indicazioni esplicite (mattonella / cue prescrittivi nel grezzo) verso i nomi
canoni del catalogo UI (checkbox). ``interventi_in_seduta`` non è fonte automatica
di ``terapie_prescritte`` né di direttive PDF per colleghi. Supporta ``numero_sedute``.

Formato persistito preferito::

    terapie_prescritte: [
      {"nome": "Massoterapia", "numero_sedute": 8},
      {"nome": "Tecarterapia", "numero_sedute": 6},
    ]

Compatibile con legacy: lista di stringhe + ``plan.numero_sedute`` globale.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

# Stesso ordine/colonne della mattonella Prescrizione in dashboard.
TERAPIE_COLONNA_SINISTRA: List[str] = [
    "Ginnastica posturale di gruppo",
    "Rieducazione posturale individuale",
    "Plantare posturale",
    "Onde d'urto (EMS)",
    "Esame baropodometrico",
    "Tecarterapia",
    "Laser",
    "Ipertermia",
    "Massoterapia",
    "Magnetoterapia",
    "EVM (Electro-Vibro-Massage)",
    "SIS Sistema super induttivo",
]

TERAPIE_COLONNA_DESTRA: List[str] = [
    "RSQ1",
    "Riatletizzazione in campo",
    "Crioultrasuono",
    "Ultrasuono",
    "Tens (TENS)",
    "Elettrostimolazione",
    "Linfodrenaggio",
    "Kinesiterapia",
    "Medicina Osteopatica",
    "Scarico Allostatico OsteoMioFasciale (metodo KNT)",
    "Kinesi propriocettiva",
    "Rinforzo muscolare",
    "Game Ready",
]

CATALOGO_TERAPIE: List[str] = TERAPIE_COLONNA_SINISTRA + TERAPIE_COLONNA_DESTRA
CATALOGO_TERAPIE_SET = frozenset(CATALOGO_TERAPIE)

# Alias colloquiali / ASR → nome catalogo (ordine: match più specifici prima).
_ALIAS_TERAPIE: Tuple[Tuple[str, str], ...] = (
    (r"scarico\s+allostatico|metodo\s+knt|\bknt\b", "Scarico Allostatico OsteoMioFasciale (metodo KNT)"),
    (r"ginnastica\s+posturale\s+di\s+gruppo|palestra\s+posturale\s+di\s+gruppo", "Ginnastica posturale di gruppo"),
    (r"rieducazione\s+posturale\s+individuale|rpg\b|rieducazione\s+posturale(?!\s+di\s+gruppo)", "Rieducazione posturale individuale"),
    (r"plantare\s+posturale|plantari\s+posturali", "Plantare posturale"),
    (r"onde\s+d['\u2019]?\s*urto|\bems\b|shockwave|shock\s*wave", "Onde d'urto (EMS)"),
    (r"esame\s+baropodometrico|baropodometr", "Esame baropodometrico"),
    (r"\btecar(?:terapia)?\b|tecarterapia|radiofrequenza|radio[\s-]?frequenza|\bdiathermy\b", "Tecarterapia"),
    (r"\blaser\b|laserterapia", "Laser"),
    (r"ipertermia", "Ipertermia"),
    (r"massoterap|massaggio(?!\s+cardiaco)|\bmassaggi\b", "Massoterapia"),
    (r"magnetoterap|magnetoterapia", "Magnetoterapia"),
    (r"\bevm\b|electro[\s-]?vibro[\s-]?massage|elettrovibromassage", "EVM (Electro-Vibro-Massage)"),
    (r"\bsis\b|sistema\s+super\s+induttivo|superinduttiv", "SIS Sistema super induttivo"),
    (r"\brsq\s*1\b|\brsq1\b", "RSQ1"),
    (r"riatletizzaz", "Riatletizzazione in campo"),
    (r"crioultrasuono|crio[\s-]?ultrasuono", "Crioultrasuono"),
    (r"\bultrasuono\b|\bultrasuoni\b|\bus\s+terapeut", "Ultrasuono"),
    (r"\btens\b", "Tens (TENS)"),
    (r"elettrostimolaz|elettro[\s-]?stimolaz|\bnmes\b", "Elettrostimolazione"),
    (r"linfodrenaggio|drenaggio\s+linfatico", "Linfodrenaggio"),
    (r"kinesiterapia|chinesiterapia", "Kinesiterapia"),
    (r"medicina\s+osteopatica|\bosteopatia\b|trattamento\s+osteopatico", "Medicina Osteopatica"),
    (r"kinesi\s+propriocettiv|propriocezione|propriocettiv", "Kinesi propriocettiva"),
    (r"rinforzo\s+muscolare|rinforzo\s+muscolare\s+selettivo", "Rinforzo muscolare"),
    (r"game\s*ready", "Game Ready"),
)

_ALIAS_COMPILED: Tuple[Tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pat, re.IGNORECASE), canon) for pat, canon in _ALIAS_TERAPIE
)

# Contesto intorno alla menzione: terapie GIÀ FATTE ≠ piano prescritto.
_RE_CTX_PREGRESSO = re.compile(
    r"(?i)\b("
    r"gi[aà]\s+(?:fatto|eseguit\w*|effettuat\w*|ricevut\w*|trattat\w*|provato)|"
    r"(?:mi|le|gli)\s+ha\s+fatto|"
    r"(?:mi|le|gli)\s+hanno\s+(?:fatto|provato)|"
    r"(?:ha|ho|hanno|aveva|avevo|abbiamo)\s+(?:fatto|eseguit\w*|effettuat\w*|provato)\b|"
    r"le\s+ho\s+provate|ho\s+provato|"
    r"non\s+ha\s+risolt|ha\s+fatto\s+peggio|stavo\s+peggio|"
    r"fino\s+a(?:d\s+)?(?:ora|adesso|quel\s+momento)|"
    r"in\s+passato|precedentemente|"
    r"iter\s+(?:gi[aà]\s+)?(?:svolto|fatto)|"
    r"terapie?\s+(?:gi[aà]\s+)?(?:fatte|effettuate|svolte|ricevute)|"
    r"trattament[oi]\s+(?:precedent\w*|pregress\w*|gi[aà]\b)|"
    r"stata\s+trattata\s+con|era\s+stata\s+trattata|"
    r"aveva\s+effettuato|effettuat[aei]\s+fino|"
    r"inizialmente\s+(?:mi\s+)?ha\s+fatto"
    r")\b"
)

_RE_CTX_PRESCRIZIONE = re.compile(
    r"(?i)\b("
    r"prescriv\w*|prescrizione|"
    r"propongo|proponiamo|indico|"
    r"facciamo\s+(?:un\s+)?(?:ciclo|tecar|laser|massagg|onde)|"
    r"ciclo\s+di\s+\d+|"
    r"ti\s+(?:faccio|prescrivo)|le\s+prescrivo|"
    r"programma\s+di|pacchetto\s+di|"
    r"da\s+(?:fare|effettuare|prescrivere)|"
    r"iniziamo\s+con|partiamo\s+con|"
    r"\d{1,2}\s*sedute\s+di|"
    r"sedute\s+di\s+(?:tecar|laser|mass|onde)|"
    r"verranno\s+applicat\w*|verr[aà]\s+applicat\w*|"
    r"applicheremo|applichiamo|"
    r"indicato\s+(?:un\s+)?ciclo|indicat[ao]\s+in\s+seduta"
    r")\b"
)

_RE_NUMERO_SEDUTE = re.compile(
    r"(?i)(?:(?:prescriv\w*|ciclo|pacchetto|programma)\w*.{0,40}?)?"
    r"(?:n[°º.]?\s*|numero\s+(?:di\s+)?)?"
    r"(?:sedute|sessioni|trattamenti)"
    r"\s*(?:(?:sono|saranno|di|:|=)\s*)?"
    r"(\d{1,2})"
    r"|"
    r"(\d{1,2})\s*(?:sedute|sessioni)\b"
    r"|"
    r"ciclo\s+di\s+(\d{1,2})\s*(?:sedute|sessioni)?"
)

_RE_EXTRA_CON_SEDUTE = re.compile(
    r"^(?P<nome>.+?)\s*(?:\|+|[:\-–—]\s*|\()\s*(?P<n>\d{1,2})\s*(?:sedute?|sessioni?)?\s*\)?\s*$",
    re.IGNORECASE,
)


def _norm_key(s: str) -> str:
    t = (s or "").strip().lower()
    t = t.replace("’", "'").replace("`", "'")
    t = re.sub(r"\s+", " ", t)
    return t


def _parse_int_sedute(val: Any) -> Optional[int]:
    if val in (None, "", 0, "0", False):
        return None
    try:
        n = int(val)
    except (TypeError, ValueError):
        return None
    return n if 1 <= n <= 100 else None


# Regressione: str(dict) + scrub prosa → "{Nome.: Massoterapia., Numero_sedute.: 8}"
# oppure repr Python: "{'nome': 'Massoterapia', 'numero_sedute': None}"
_RE_CORRUPTED_VOCE_DICT = re.compile(
    r"(?is)\{\s*['\"]?(?:Nome|nome|terapia|name|label)\.?['\"]?\s*:\s*"
    r"['\"]?(?P<nome>[^,'\"}\n]+?)['\"]?\s*"
    r"(?:,\s*['\"]?(?:Numero_sedute|numero_sedute|sedute)\.?['\"]?\s*:\s*"
    r"(?P<n>None|null|\d{1,2}|['\"]\d{1,2}['\"]))?\s*\}",
)


def _parse_voce_corrotta(s: str) -> Optional[Tuple[str, Optional[int]]]:
    raw = (s or "").strip()
    if not raw:
        return None
    # repr Python di dict (anche con None)
    if raw.startswith("{") and ("nome" in raw.lower() or "terapia" in raw.lower()):
        try:
            import ast

            obj = ast.literal_eval(raw)
            if isinstance(obj, dict):
                nome = str(
                    obj.get("nome")
                    or obj.get("terapia")
                    or obj.get("name")
                    or obj.get("label")
                    or ""
                ).strip()
                # ricorsione su nome ancora corrotto
                if nome.startswith("{") and ":" in nome:
                    inner = _parse_voce_corrotta(nome)
                    if inner:
                        return inner
                n = _parse_int_sedute(
                    obj.get("numero_sedute")
                    or obj.get("sedute")
                    or obj.get("n_sedute")
                )
                if nome:
                    return nome, n
        except Exception:
            pass
    m = _RE_CORRUPTED_VOCE_DICT.search(raw)
    if not m:
        return None
    nome = (m.group("nome") or "").strip().rstrip(".")
    if not nome:
        return None
    n_raw = m.groupdict().get("n")
    if str(n_raw).strip().lower() in ("none", "null", ""):
        n = None
    else:
        n = _parse_int_sedute(n_raw)
    return nome, n


def nome_voce_prescrizione(voce: Any) -> str:
    """Estrae il nome terapia da stringa legacy o dict ``{nome, numero_sedute}``."""
    if isinstance(voce, dict):
        nome = str(
            voce.get("nome")
            or voce.get("terapia")
            or voce.get("name")
            or voce.get("label")
            or ""
        ).strip()
        # nome può essere a sua volta uno str(dict) corrotto
        if nome.startswith("{") and (":" in nome):
            recovered = _parse_voce_corrotta(nome)
            if recovered and recovered[0]:
                return recovered[0]
        if nome:
            return nome
        # fallback: intero dict serializzato male come unica chiave
        recovered = _parse_voce_corrotta(str(voce))
        return recovered[0] if recovered else ""
    if isinstance(voce, str):
        recovered = _parse_voce_corrotta(voce)
        if recovered:
            return recovered[0]
        m = _RE_EXTRA_CON_SEDUTE.match(voce.strip())
        if m:
            return (m.group("nome") or "").strip()
        return voce.strip()
    return str(voce or "").strip()


def sedute_voce_prescrizione(voce: Any) -> Optional[int]:
    if isinstance(voce, dict):
        for k in ("numero_sedute", "sedute", "n_sedute", "sessions"):
            n = _parse_int_sedute(voce.get(k))
            if n:
                return n
        nome = str(voce.get("nome") or "").strip()
        if nome.startswith("{"):
            recovered = _parse_voce_corrotta(nome)
            if recovered and recovered[1] is not None:
                return recovered[1]
        return None
    if isinstance(voce, str):
        recovered = _parse_voce_corrotta(voce)
        if recovered and recovered[1] is not None:
            return recovered[1]
        m = _RE_EXTRA_CON_SEDUTE.match(voce.strip())
        if m:
            return _parse_int_sedute(m.group("n"))
    return None


def normalizza_voci_prescrizione(
    raw: Any,
    numero_sedute_globale: Any = None,
) -> List[Dict[str, Any]]:
    """
    Normalizza ``terapie_prescritte`` a lista di ``{nome, numero_sedute}``.

    Se una voce non ha sedute proprie e c'è un ``numero_sedute`` globale, lo usa
    come fallback (migrazione dalle schede legacy).
    """
    globale = _parse_int_sedute(numero_sedute_globale)
    if raw is None:
        items: List[Any] = []
    elif isinstance(raw, list):
        items = raw
    elif isinstance(raw, str) and raw.strip():
        items = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    else:
        items = []

    out: List[Dict[str, Any]] = []
    seen = set()
    for item in items:
        nome = nome_voce_prescrizione(item)
        if not nome:
            continue
        key = _norm_key(nome)
        if key in seen:
            continue
        seen.add(key)
        n = sedute_voce_prescrizione(item)
        if n is None:
            n = globale
        out.append({"nome": nome, "numero_sedute": n})
    return out


def nomi_da_voci(raw: Any) -> List[str]:
    return [v["nome"] for v in normalizza_voci_prescrizione(raw) if v.get("nome")]


def sedute_map_da_voci(raw: Any, numero_sedute_globale: Any = None) -> Dict[str, Optional[int]]:
    return {
        v["nome"]: v.get("numero_sedute")
        for v in normalizza_voci_prescrizione(raw, numero_sedute_globale)
    }


def serializza_voci_prescrizione(voci: Iterable[Any]) -> List[Dict[str, Any]]:
    """Sempre lista di dict canoniche (per persistenza SOAP)."""
    out: List[Dict[str, Any]] = []
    seen = set()
    for v in voci or []:
        if isinstance(v, dict) and (v.get("nome") or v.get("terapia")):
            nome = nome_voce_prescrizione(v)
            n = sedute_voce_prescrizione(v)
        else:
            nome = nome_voce_prescrizione(v)
            n = sedute_voce_prescrizione(v)
        if not nome:
            continue
        key = _norm_key(nome)
        if key in seen:
            continue
        seen.add(key)
        out.append({"nome": nome, "numero_sedute": n})
    return out


def numero_sedute_globale_da_voci(voci: Iterable[Dict[str, Any]]) -> Optional[int]:
    """Legacy ``numero_sedute``: unico valore se tutte le voci con sedute coincidono."""
    nums = []
    for v in voci or []:
        if not isinstance(v, dict):
            continue
        n = _parse_int_sedute(v.get("numero_sedute"))
        if n:
            nums.append(n)
    if not nums:
        return None
    if len(set(nums)) == 1:
        return nums[0]
    return None


def format_voce_prescrizione_label(voce: Any) -> str:
    """Etichetta UI/PDF: ``Massoterapia — 8 sedute`` oppure solo il nome."""
    nome = nome_voce_prescrizione(voce)
    n = sedute_voce_prescrizione(voce)
    if not nome:
        return ""
    if n:
        return f"{nome} — {n} sedute"
    return nome


def parse_extra_terapie_lines(text: str) -> List[Dict[str, Any]]:
    """Parsa textarea extra: ``Nome`` oppure ``Nome | 8`` / ``Nome (8)``."""
    out: List[Dict[str, Any]] = []
    for ln in (text or "").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        out.append(
            {
                "nome": nome_voce_prescrizione(ln),
                "numero_sedute": sedute_voce_prescrizione(ln),
            }
        )
    return [v for v in out if v.get("nome")]


def extra_terapie_a_testo(voci: Iterable[Any], catalogo: Optional[Iterable[str]] = None) -> str:
    cat = set(catalogo or CATALOGO_TERAPIE_SET)
    lines: List[str] = []
    for v in normalizza_voci_prescrizione(voci):
        nome = v.get("nome") or ""
        if nome in cat:
            continue
        n = v.get("numero_sedute")
        lines.append(f"{nome} | {n}" if n else nome)
    return "\n".join(lines)


def is_voce_catalogo_prescrizione(voce: Any) -> bool:
    nome = nome_voce_prescrizione(voce)
    if not nome:
        return False
    if nome in CATALOGO_TERAPIE_SET:
        return True
    return bool(mappa_terapie_da_testo(nome))


def _finestra_contesto(blob: str, start: int, end: int, *, raggio: int = 110) -> Tuple[str, int]:
    """Ritorna (testo_finestra, indice_centro_match_nella_finestra)."""
    a = max(0, start - raggio)
    b = min(len(blob), end + raggio)
    mid = ((start + end) // 2) - a
    return blob[a:b], max(0, mid)


def _distanza_cue(rx: re.Pattern[str], win: str, mid: int) -> Optional[int]:
    best: Optional[int] = None
    for m in rx.finditer(win or ""):
        d = min(abs(m.start() - mid), abs(m.end() - mid))
        if best is None or d < best:
            best = d
    return best


def _classifica_contesto_terapia(win: str, mid: int = -1) -> str:
    """pregresso | prescrizione | neutro — se entrambe le cue, vince la più vicina al match."""
    if mid < 0:
        mid = len(win or "") // 2
    d_pre = _distanza_cue(_RE_CTX_PREGRESSO, win, mid)
    d_presc = _distanza_cue(_RE_CTX_PRESCRIZIONE, win, mid)
    if d_pre is not None and d_presc is not None:
        return "pregresso" if d_pre <= d_presc else "prescrizione"
    if d_presc is not None:
        return "prescrizione"
    if d_pre is not None:
        return "pregresso"
    return "neutro"


def _occorrenze_alias(blob: str, rx: re.Pattern[str]) -> List[Tuple[int, int]]:
    return [(m.start(), m.end()) for m in rx.finditer(blob or "")]


def mappa_terapie_da_testo(
    testo: str,
    *,
    escludi_pregresso: bool = True,
    solo_con_cue_prescrizione: bool = False,
) -> List[str]:
    """
    Estrae voci catalogo da un blocco di testo (ordine di prima occorrenza).

    - ``escludi_pregresso``: ignora menzioni in finestre «già fatto / mi ha fatto / non ha risolto».
    - ``solo_con_cue_prescrizione``: (tipico sulla trascrizione grezza) tiene solo menzioni
      con cue di piano («prescriviamo», «ciclo di N», «verranno applicate», …).
    """
    if not (testo or "").strip():
        return []
    blob = str(testo)
    found: List[str] = []
    seen = set()

    # Testo corto = etichetta già strutturata (voce piano / checkbox): niente filtro cue.
    corto = len(blob.strip()) <= 80 and "\n" not in blob.strip()

    def _classi_per_spans(spans: List[Tuple[int, int]]) -> List[str]:
        out_c: List[str] = []
        for a, b in spans:
            win, mid = _finestra_contesto(blob, a, b)
            out_c.append(_classifica_contesto_terapia(win, mid))
        return out_c

    for rx, canon in _ALIAS_COMPILED:
        if canon in seen:
            continue
        spans = _occorrenze_alias(blob, rx)
        if not spans and _norm_key(canon) in _norm_key(blob):
            idx = _norm_key(blob).find(_norm_key(canon))
            if idx >= 0:
                spans = [(idx, idx + len(canon))]
        if not spans:
            continue
        classi = _classi_per_spans(spans)
        if escludi_pregresso and classi and all(c == "pregresso" for c in classi):
            continue
        if solo_con_cue_prescrizione and not corto:
            if not any(c == "prescrizione" for c in classi):
                continue
        elif escludi_pregresso and not corto:
            if not any(c != "pregresso" for c in classi):
                continue
        found.append(canon)
        seen.add(canon)

    # Nomi catalogo già canonici in stringhe corte (evita di perdere «Laser» solo)
    if corto:
        low = _norm_key(blob)
        for canon in CATALOGO_TERAPIE:
            if canon in seen:
                continue
            if _norm_key(canon) == low or _norm_key(canon) in low:
                found.append(canon)
                seen.add(canon)
    return found


def mappa_terapie_da_voci(voci: Iterable[Any]) -> List[str]:
    out: List[str] = []
    seen = set()
    for v in voci or []:
        nome = nome_voce_prescrizione(v) if not isinstance(v, str) else str(v).strip()
        if not nome and isinstance(v, str):
            nome = v.strip()
        if isinstance(v, str):
            nome = v.strip()
        if not nome:
            continue
        for canon in mappa_terapie_da_testo(
            nome, escludi_pregresso=True, solo_con_cue_prescrizione=False
        ):
            if canon not in seen:
                out.append(canon)
                seen.add(canon)
    return out


def terapie_pregresse_solo_in_trascrizione(
    trascrizione: str,
    *,
    eccezioni: Optional[Iterable[str]] = None,
) -> List[str]:
    """
    Catalogo menzionato solo come già effettuato (nessuna finestra prescrittiva).
    Usato per ripulire ``terapie_prescritte`` contaminate dall'iter pregresso.
    """
    tx = str(trascrizione or "")
    if len(tx.strip()) < 40:
        return []
    keep = {str(x).strip() for x in (eccezioni or []) if str(x).strip()}
    pregresse: List[str] = []
    for rx, canon in _ALIAS_COMPILED:
        if canon in keep:
            continue
        spans = _occorrenze_alias(tx, rx)
        if not spans:
            continue
        classi: List[str] = []
        for a, b in spans:
            win, mid = _finestra_contesto(tx, a, b)
            classi.append(_classifica_contesto_terapia(win, mid))
        if classi and all(c == "pregresso" for c in classi):
            pregresse.append(canon)
        elif classi and any(c == "pregresso" for c in classi) and not any(
            c == "prescrizione" for c in classi
        ):
            # Solo pregresso + neutro (nessun cue di piano) → non è prescrizione
            pregresse.append(canon)
    return pregresse


def estrai_numero_sedute(testo: str) -> Optional[int]:
    if not (testo or "").strip():
        return None
    m = _RE_NUMERO_SEDUTE.search(str(testo))
    if not m:
        return None
    for g in m.groups():
        if g is None:
            continue
        n = _parse_int_sedute(g)
        if n:
            return n
    return None


def propone_prescrizione(
    *,
    plan: Optional[Dict[str, Any]] = None,
    trascrizione: str = "",
    voci_extra: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    plan = plan if isinstance(plan, dict) else {}
    chunks: List[str] = []
    # Solo voci già in mattonella / modifiche esplicite.
    # Non usare interventi_in_seduta / raccomandazioni_immediate / esercizi_autocura:
    # spesso sono ipotesi AI o autocura, non prescrizioni documentate per il futuro.
    for key in (
        "terapie_prescritte",
        "modifiche_terapeutiche",
    ):
        raw = plan.get(key)
        if key == "terapie_prescritte":
            chunks.extend(nomi_da_voci(raw))
            continue
        if isinstance(raw, list):
            chunks.extend(str(x) for x in raw if str(x).strip())
        elif isinstance(raw, str) and raw.strip():
            chunks.append(raw)
    if voci_extra:
        chunks.extend(str(x) for x in voci_extra if str(x).strip())

    # Piano strutturato: mappa libera (ma senza finestre «già fatto»).
    terapie = mappa_terapie_da_voci(chunks)
    blob_plan = "\n".join(chunks)
    for t in mappa_terapie_da_testo(
        blob_plan, escludi_pregresso=True, solo_con_cue_prescrizione=False
    ):
        if t not in terapie:
            terapie.append(t)

    # Trascrizione grezza: SOLO menzioni con cue di vera prescrizione/piano.
    # Evita di copiare Laser/Tecar/Massaggio dell'iter già svolto in «Prescrizione / percorso».
    tx = str(trascrizione or "").strip()
    if tx:
        from_tx = mappa_terapie_da_testo(
            tx, escludi_pregresso=True, solo_con_cue_prescrizione=True
        )
        for t in from_tx:
            if t not in terapie:
                terapie.append(t)

    # Togli voci che in trascrizione compaiono solo come pregresso.
    # Non proteggere da interventi_in_seduta (ipotesi AI ≠ prescrizione futura).
    if tx:
        da_piano = set(
            mappa_terapie_da_voci(list(plan.get("modifiche_terapeutiche") or []))
        )
        for junk in terapie_pregresse_solo_in_trascrizione(tx, eccezioni=da_piano):
            while junk in terapie:
                terapie.remove(junk)

    sedute_n = _parse_int_sedute(plan.get("numero_sedute"))
    if not sedute_n:
        sedute_n = estrai_numero_sedute(blob_plan)
    if not sedute_n and tx:
        # Sedute solo da finestre prescrittive, non da «ho fatto 10 sedute di laser»
        sedute_n = estrai_numero_sedute(tx) if _RE_CTX_PRESCRIZIONE.search(tx) else None

    return {
        "terapie": terapie,
        "numero_sedute": sedute_n,
        "sedute_per_terapia": sedute_map_da_voci(
            plan.get("terapie_prescritte"), plan.get("numero_sedute")
        ),
        "fonte": "prescrizione_fisioterapica",
    }


def ripulisci_terapie_pregresse_da_plan(
    plan: Dict[str, Any],
    *,
    trascrizione: str = "",
) -> Dict[str, Any]:
    """Rimuove da ``terapie_prescritte`` le modalità solo citate come già effettuate."""
    if not isinstance(plan, dict):
        return {}
    tx = (trascrizione or "").strip() or str(plan.get("_trascrizione_riferimento") or "").strip()
    if not tx:
        return plan
    # Eccezioni: solo modifiche esplicite — non interventi AI né le stesse prescritte
    # (altrimenti il ripulisci non toglierebbe mai i leak da pregresso).
    da_piano = set(
        mappa_terapie_da_voci(list(plan.get("modifiche_terapeutiche") or []))
    )
    junk = set(terapie_pregresse_solo_in_trascrizione(tx, eccezioni=da_piano))
    if not junk:
        return plan
    esistenti = normalizza_voci_prescrizione(
        plan.get("terapie_prescritte"), plan.get("numero_sedute")
    )
    kept = [v for v in esistenti if v.get("nome") not in junk]
    if len(kept) == len(esistenti):
        return plan
    plan["terapie_prescritte"] = serializza_voci_prescrizione(kept)
    plan["numero_sedute"] = numero_sedute_globale_da_voci(plan["terapie_prescritte"])
    plan["_prescrizione_ripulita_pregresso"] = sorted(junk)
    return plan


def applica_prescrizione_a_plan(
    plan: Dict[str, Any],
    *,
    trascrizione: str = "",
    solo_se_vuoto: bool = True,
    voci_extra: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    if not isinstance(plan, dict):
        return {}
    # Prima ripulisci eventuali terapie pregresse già salvate per errore
    ripulisci_terapie_pregresse_da_plan(plan, trascrizione=trascrizione)

    prop = propone_prescrizione(plan=plan, trascrizione=trascrizione, voci_extra=voci_extra)
    proposte: List[str] = list(prop.get("terapie") or [])
    if not proposte and not prop.get("numero_sedute"):
        return plan

    esistenti = normalizza_voci_prescrizione(
        plan.get("terapie_prescritte"), plan.get("numero_sedute")
    )
    catalog_esistenti = [v for v in esistenti if v["nome"] in CATALOGO_TERAPIE_SET]
    altre = [v for v in esistenti if v["nome"] not in CATALOGO_TERAPIE_SET]

    if solo_se_vuoto and catalog_esistenti:
        if not plan.get("numero_sedute") and prop.get("numero_sedute"):
            plan["numero_sedute"] = prop["numero_sedute"]
        return plan

    sedute_fallback = prop.get("numero_sedute")
    by_nome: Dict[str, Dict[str, Any]] = {v["nome"]: dict(v) for v in catalog_esistenti}
    for nome in proposte:
        if nome not in by_nome:
            by_nome[nome] = {"nome": nome, "numero_sedute": sedute_fallback}
        elif by_nome[nome].get("numero_sedute") is None and sedute_fallback:
            by_nome[nome]["numero_sedute"] = sedute_fallback

    merged = list(by_nome.values()) + altre
    plan["terapie_prescritte"] = serializza_voci_prescrizione(merged)
    plan["numero_sedute"] = numero_sedute_globale_da_voci(plan["terapie_prescritte"])
    if plan["numero_sedute"] is None and sedute_fallback and not solo_se_vuoto:
        if not any(v.get("numero_sedute") for v in plan["terapie_prescritte"]):
            for v in plan["terapie_prescritte"]:
                if v["nome"] in CATALOGO_TERAPIE_SET:
                    v["numero_sedute"] = sedute_fallback
            plan["numero_sedute"] = sedute_fallback

    plan["_prescrizione_auto"] = {
        "terapie": list(proposte),
        "numero_sedute": prop.get("numero_sedute"),
    }
    return plan


HEADER_INTERVENTI_PIANO = "Interventi e indicazioni in seduta (da Piano P)"
HEADER_PROPOSTE_AI_PENDENTI = (
    "Proposte AI (da validare — non sono direttive terapeutiche)"
)
# Phase A priorità CF: supersede semanticamente HEADER_PROPOSTE_AI per review print.
# Alias legacy HEADER_PROPOSTE_AI_PENDENTI resta per regressioni #29; il composer
# review usa HEADER_PRIORITA_CF.
try:
    from core.priorita_clinico_funzionali import (  # noqa: F401
        HEADER_PRIORITA_CF,
        HEADER_PRIORITA_CF_REVIEW,
    )
except Exception:  # pragma: no cover
    HEADER_PRIORITA_CF = (
        "Priorità clinico-funzionali – Analisi AI da validare"
    )
    HEADER_PRIORITA_CF_REVIEW = (
        "Priorità clinico-funzionali (AI da validare — non sono direttive terapeutiche)"
    )
EMPTY_INDICAZIONI_DOCUMENTATE = "Nessuna indicazione terapeutica documentata"

# Motivo tautologico in coda: «Trattamento del trigemino (per trigemino)»
_RX_MOTIVO_PER_CODA = re.compile(
    r"(?i)\s*\(\s*per\s+(?:il|la|lo|l['\u2019]|i|le|un|una)?\s*(.+?)\s*\)\s*\.?$"
)
_RX_TOKEN_CLINICI = re.compile(
    r"(?i)[a-zàèéìòù]{3,}(?:['\u2019][a-zàèéìòù]+)?"
)
_STOP_MOTIVO_PER = frozenset(
    {
        "per",
        "del",
        "della",
        "dello",
        "dei",
        "degli",
        "delle",
        "di",
        "da",
        "dal",
        "dalla",
        "il",
        "la",
        "lo",
        "i",
        "le",
        "un",
        "una",
        "al",
        "alla",
        "allo",
        "ai",
        "agli",
        "alle",
        "con",
        "sul",
        "sulla",
        "nel",
        "nella",
        "e",
        "ed",
        "o",
        "od",
        "a",
        "in",
        "su",
    }
)


def _token_clinici(text: str) -> List[str]:
    out: List[str] = []
    for m in _RX_TOKEN_CLINICI.finditer(str(text or "").lower()):
        tok = m.group(0).replace("\u2019", "'")
        if tok in _STOP_MOTIVO_PER:
            continue
        out.append(tok)
    return out


def _motivo_per_tautologico(base: str, motivo: str) -> bool:
    """True se il motivo ``(per …)`` ripete solo token già presenti nella tecnica."""
    base_toks = set(_token_clinici(base))
    motivo_toks = _token_clinici(motivo)
    if not base_toks or not motivo_toks:
        return False
    # Tutti i token del motivo sono già nella tecnica (es. trigemino ⊂ trattamento del trigemino)
    if all(t in base_toks for t in motivo_toks):
        return True
    # Stem corto: «trigemino» vs «trigeminale», «polso» vs «polsi»
    for mt in motivo_toks:
        stem = mt[: max(4, len(mt) - 1)]
        if not any(bt == mt or bt.startswith(stem) or mt.startswith(bt[: max(4, len(bt) - 1)]) for bt in base_toks):
            return False
    return True


def strip_tautologia_motivo_per(voce: str) -> str:
    """Rimuove coda ``(per X)`` tautologica; lascia motivi informativi intatti."""
    t = str(voce or "").strip()
    if not t:
        return ""
    m = _RX_MOTIVO_PER_CODA.search(t)
    if not m:
        return t
    base = t[: m.start()].strip().rstrip(" .;")
    motivo = (m.group(1) or "").strip()
    if base and motivo and _motivo_per_tautologico(base, motivo):
        return base
    return t


def filtra_proposte_anti_tautologia(voci: Iterable[Any]) -> List[str]:
    """Soft filter display/export: toglie ``(per X)`` tautologici; non muta il Plan."""
    out: List[str] = []
    seen: set = set()
    for v in voci or []:
        cleaned = strip_tautologia_motivo_per(str(v or "").strip())
        if not cleaned:
            continue
        key = _norm_riga_indicazione(cleaned)
        if not key or key in seen:
            continue
        out.append(cleaned)
        seen.add(key)
    return out


def lista_interventi_piano(
    plan: Optional[Dict[str, Any]],
    *,
    anti_tautologia: bool = True,
) -> List[str]:
    """Voci da ``interventi_in_seduta`` (fallback ``raccomandazioni_immediate``).

    Sono tipicamente ipotesi/proposte di piano, non prescrizioni documentate.
    Non usarle come fonte automatica di ``terapie_prescritte`` né come direttive PDF.
    Con ``anti_tautologia`` (default) toglie etichette ``X (per X)`` in sola lettura.
    """
    plan = plan if isinstance(plan, dict) else {}
    raw = plan.get("interventi_in_seduta")
    if not raw:
        raw = plan.get("raccomandazioni_immediate")
    if isinstance(raw, list):
        voci = [str(x).strip() for x in raw if str(x).strip()]
    elif isinstance(raw, str) and raw.strip():
        voci = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    else:
        voci = []
    if anti_tautologia:
        return filtra_proposte_anti_tautologia(voci)
    return voci


def note_libere_indicazioni(plan: Optional[Dict[str, Any]]) -> str:
    plan = plan if isinstance(plan, dict) else {}
    return str(
        plan.get("indicazioni_terapista") or plan.get("note_prescrizione") or ""
    ).strip()


def lista_indicazioni_documentate(plan: Optional[Dict[str, Any]]) -> List[str]:
    """Indicazioni operative documentate (note terapista), non proposte AI di Piano P."""
    note = note_libere_indicazioni(plan)
    if not note:
        return []
    out: List[str] = []
    seen: set = set()
    for ln in note.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        key = _norm_riga_indicazione(ln)
        if key.startswith("interventi e indicazioni in seduta"):
            continue
        if key in ("note aggiuntive:", "note aggiuntive"):
            continue
        if key.startswith("proposte ai"):
            continue
        if key.startswith("priorit") and "clinico" in key:
            continue
        if key in seen:
            continue
        out.append(ln)
        seen.add(key)
    return out


def indicazioni_note_per_export(plan: Optional[Dict[str, Any]]) -> str:
    """
    Note documentate per PDF/export.

    Non ripete righe identiche a proposte AI ancora in ``interventi_in_seduta``
    (quelle restano etichettate a parte, se mostrate).
    """
    documentate = lista_indicazioni_documentate(plan)
    if not documentate:
        return ""
    proposte = {_norm_riga_indicazione(x) for x in lista_interventi_piano(plan)}
    try:
        from core.priorita_clinico_funzionali import format_priorita_per_review_print

        for p in format_priorita_per_review_print(plan):
            proposte.add(_norm_riga_indicazione(p))
    except Exception:
        pass
    lines: List[str] = []
    for ln in documentate:
        if _norm_riga_indicazione(ln) in proposte:
            continue
        lines.append(ln)
    return "\n".join(lines).strip()


def _voce_overlap_piano(nome_prescrizione: str, voce_plan: str) -> bool:
    """True se prescrizione e voce piano descrivono la stessa indicazione."""
    nt = _norm_key(nome_prescrizione)
    try:
        from core.plan_trattamento import _norm_plan_key

        np = _norm_plan_key(voce_plan)
    except Exception:
        np = _norm_key(voce_plan)
    if not nt or not np:
        return False
    if nt == np or nt in np or np in nt:
        return True
    for mp in mappa_terapie_da_testo(voce_plan):
        if _norm_key(mp) == nt:
            return True
    for mn in mappa_terapie_da_testo(nome_prescrizione):
        mk = _norm_key(mn)
        if mk == np or mk in np or np in mk:
            return True
    return False


_RE_AUTOCURA_ADVICE = re.compile(
    r"(?i)\b("
    r"evitare|non\s+(?:fare|sollevare|caricare)|riposo|autocura|"
    r"fisioterapia\s+leggera|esercizi?\s+di\s+|"
    r"esercizio\s+di\s+|stretching|circonduzion|mobilità\s+del\s+piede|"
    r"respirazione\s+diaframmatica|esercizi\s+di\s+respirazione|"
    r"massaggio\s+leggero|consentito\s+massaggio|"
    r"continuare\s+esercizi|domiciliar"
    r")\b"
)


def _looks_like_autocura_advice(nome: str) -> bool:
    """Indicazioni domiciliari / esercizi, non voci catalogo prescrizione."""
    if nome in CATALOGO_TERAPIE_SET:
        return False
    n = nome or ""
    if _RE_AUTOCURA_ADVICE.search(n):
        return True
    # Testi lunghi tipo scheda esercizio (non nome catalogo corto)
    if len(n) > 80 and re.search(r"(?i)\b(?:secondi|volte\s+al\s+giorno|posizionare)\b", n):
        return True
    return False


def consolida_prescrizione_vs_piano(plan: Dict[str, Any]) -> Dict[str, Any]:
    """
    Evita triplicazioni P: terapie_prescritte **solo catalogo**;
    esercizi/autocura restano in esercizi_autocura (spill da mattonella).
    """
    if not isinstance(plan, dict):
        return {}
    try:
        from core.plan_trattamento import CHIAVE_ESERCIZI, CHIAVE_INTERVENTI, _lista_stringhe, _norm_plan_key
    except Exception:
        return plan

    voci = normalizza_voci_prescrizione(
        plan.get("terapie_prescritte"), plan.get("numero_sedute")
    )
    esercizi = _lista_stringhe(plan.get(CHIAVE_ESERCIZI) or plan.get("esercizi_autocura"))

    catalog_voci: List[Dict[str, Any]] = []
    spill_esercizi: List[str] = []

    for v in voci:
        nome = str(v.get("nome") or "").strip()
        if not nome:
            continue
        # Schede esercizio / autocura → mai mattonella
        if _looks_like_autocura_advice(nome) or (
            len(nome) > 80 and not is_voce_catalogo_prescrizione(nome)
        ):
            spill_esercizi.append(nome)
            continue
        # Catalogo, alias SportHealth (EVM/Tens) o extra corti tipo Idrokinesiterapia
        if (
            nome in CATALOGO_TERAPIE_SET
            or is_voce_catalogo_prescrizione(nome)
            or len(nome) <= 80
        ):
            catalog_voci.append(v)
            continue
        spill_esercizi.append(nome)

    seen_e = {_norm_plan_key(x) for x in esercizi}
    for s in spill_esercizi:
        k = _norm_plan_key(s)
        if k and k not in seen_e:
            esercizi.append(s)
            seen_e.add(k)

    catalog_names = [
        v["nome"] for v in catalog_voci if v.get("nome") in CATALOGO_TERAPIE_SET
    ]
    esercizi_out: List[str] = []
    for e in esercizi:
        # Non ripetere in autocura un nome già in mattonella catalogo
        if any(_norm_plan_key(e) == _norm_plan_key(cn) for cn in catalog_names):
            continue
        # Evita mirror grezzo tipo «Continuare esercizi…» se ci sono già schede esercizio
        if _looks_like_autocura_advice(e) and len(e) < 60 and any(
            len(x) > 60 for x in esercizi
        ):
            if re.search(r"(?i)continuare\s+esercizi|fisioterapia\s+domiciliar", e):
                continue
        esercizi_out.append(e)

    plan["terapie_prescritte"] = serializza_voci_prescrizione(catalog_voci)
    plan[CHIAVE_ESERCIZI] = esercizi_out
    plan["esercizi_autocura"] = list(esercizi_out)
    glob = numero_sedute_globale_da_voci(plan["terapie_prescritte"])
    if glob is not None:
        plan["numero_sedute"] = glob
    elif not plan["terapie_prescritte"]:
        plan.pop("numero_sedute", None)
    return plan


def _norm_riga_indicazione(s: str) -> str:
    t = (s or "").strip().lower()
    t = re.sub(r"^[\s•\-–—*]+", "", t)
    t = re.sub(r"\s+", " ", t)
    return t


def compone_indicazioni_per_terapista(
    plan: Optional[Dict[str, Any]],
    *,
    note_extra: Optional[str] = None,
    include_proposte_ai: bool = False,
    include_priorita_ai: Optional[bool] = None,
) -> str:
    """
    Testo indicazioni per collega.

    - Direttive: solo note documentate (``indicazioni_terapista`` / ``note_prescrizione``).
    - Default AI off: PDF/stampa collega senza priorità AI né tecniche.
    - Review (``include_priorita_ai`` / alias ``include_proposte_ai``): appende
      ``priorita_clinico_funzionali`` sotto ``HEADER_PRIORITA_CF_REVIEW``.
      **Non** ripubblica ``interventi_in_seduta`` come «Proposte AI».
    """
    plan = plan if isinstance(plan, dict) else {}
    if include_priorita_ai is None:
        include_priorita_ai = bool(include_proposte_ai)
    # Selective rollback: anche «revisione» non dumpa priorita CF se display OFF.
    try:
        from core.priorita_clinico_funzionali import priorita_cf_auto_display_enabled

        if not priorita_cf_auto_display_enabled():
            include_priorita_ai = False
    except Exception:
        include_priorita_ai = False
    if note_extra is not None:
        documentate = [
            ln.strip()
            for ln in str(note_extra).splitlines()
            if ln.strip()
            and not _norm_riga_indicazione(ln).startswith("interventi e indicazioni")
            and _norm_riga_indicazione(ln)
            not in ("note aggiuntive:", "note aggiuntive")
            and not (
                _norm_riga_indicazione(ln).startswith("priorit")
                and "clinico" in _norm_riga_indicazione(ln)
            )
        ]
    else:
        documentate = lista_indicazioni_documentate(plan)

    priorita_lines: List[str] = []
    if include_priorita_ai:
        try:
            from core.priorita_clinico_funzionali import format_priorita_per_review_print

            priorita_lines = format_priorita_per_review_print(plan)
        except Exception:
            priorita_lines = []

    # Evita di ripetere una riga documentata anche nella sezione priorità
    seen_doc = {_norm_riga_indicazione(x) for x in documentate}
    priorita_lines = [
        x for x in priorita_lines if _norm_riga_indicazione(x.splitlines()[0]) not in seen_doc
    ]

    parts: List[str] = []
    if documentate:
        parts.extend(documentate)
    if include_priorita_ai:
        if parts:
            parts.append("")
        parts.append(HEADER_PRIORITA_CF_REVIEW + ":")
        if priorita_lines:
            # Blocchi multi-riga: prima riga bullet, evidenze+fonte sotto (prominent)
            for block in priorita_lines:
                blines = [ln for ln in str(block).splitlines() if ln.strip()]
                if not blines:
                    continue
                parts.append(f"• {blines[0]}")
                parts.extend(blines[1:])
        else:
            # Phase A: senza generator (Phase B) il campo è spesso assente —
            # empty-state esplicito, non silenzio «strano».
            try:
                from core.priorita_clinico_funzionali import EMPTY_PRIORITA_CF_REVIEW

                empty_msg = EMPTY_PRIORITA_CF_REVIEW
            except Exception:  # pragma: no cover
                empty_msg = (
                    "Nessuna priorità clinico-funzionale da validare — "
                    "il blocco Evidenze compare quando esistono priorità"
                )
            parts.append(f"• {empty_msg}")
    return "\n".join(parts).strip()


def separa_catalogo_da_voci(voci: Iterable[Any]) -> Tuple[List[str], List[str]]:
    """Spezza in (nomi catalogo, resto non catalogo)."""
    catalog: List[str] = []
    resto: List[str] = []
    seen = set()
    for v in voci or []:
        nome = nome_voce_prescrizione(v)
        if not nome:
            continue
        mapped = mappa_terapie_da_testo(nome)
        if nome in CATALOGO_TERAPIE_SET:
            if nome not in seen:
                catalog.append(nome)
                seen.add(nome)
        elif mapped and _norm_key(nome) == _norm_key(mapped[0]):
            for m in mapped:
                if m not in seen:
                    catalog.append(m)
                    seen.add(m)
        elif mapped:
            for m in mapped:
                if m not in seen:
                    catalog.append(m)
                    seen.add(m)
        else:
            resto.append(nome)
    return catalog, resto
