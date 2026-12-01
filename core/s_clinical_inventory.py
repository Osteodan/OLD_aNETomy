# -*- coding: utf-8 -*-
"""
Inventario clinico S da grezzo ASR — sorgente unica per Step1 e SOAP scrub.

Evidence-gated, deterministico, nessuna chiamata LLM.
Popola linee per ``sintomi_attuali`` / ``storia_recente`` e path-of-care.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set, Tuple

_RX_TS = re.compile(r"\d{1,2}:\d{2}\s*")


def _norm_key(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").lower().strip())[:160]


def _clean_transcript(transcript: str) -> str:
    raw = _RX_TS.sub(" ", str(transcript or ""))
    return re.sub(r"\s+", " ", raw).strip()


def _add_line(out: List[str], line: str, *, seen: Set[str]) -> None:
    s = re.sub(r"\s+", " ", str(line or "")).strip(" ,;.")
    if not s or len(s) < 10:
        return
    if not s[0].isupper():
        s = s[0].upper() + s[1:]
    if not s.endswith((".", "!", "?")):
        s += "."
    k = _norm_key(s)
    if not k or k in seen:
        return
    if any(k[:48] in x or x[:48] in k for x in seen):
        return
    seen.add(k)
    out.append(s)


# Elenco ASR «spalla destra sinistra» (senza congiunzione) ≠ bilaterale clinico.
_RX_LAT_LISTING_NO_CONJ = re.compile(
    r"(?i)(?:destr[oaie]|\bdx\b)\s+(?:sinistr[oaie]|\bsx\b)|"
    r"(?:sinistr[oaie]|\bsx\b)\s+(?:destr[oaie]|\bdx\b)"
)
_RX_LAT_BILAT_WORD = re.compile(
    r"(?i)\bbilater|\bentramb|\bambedue|\btutte\s+e\s+due\b"
)
_RX_LAT_BILAT_ATTEST = re.compile(
    r"(?i)\bbilater|\bentramb|\bambedue"
)
_RX_LAT_BILAT_CONJ = re.compile(
    r"(?i)(?:destr[oaie]|dx)\s+e\s+(?:la\s+|il\s+)?(?:sinistr[oaie]|sx)|"
    r"(?:sinistr[oaie]|sx)\s+e\s+(?:la\s+|il\s+)?(?:destr[oaie]|dx)"
)
_RX_LATO_ANY = re.compile(
    r"(?i)\b(?P<s>destr[oaie]|sinistr[oaie]|dx|sx)\b"
)
# Postura/reperti O: usati su finestre larghe (non annullano lemma+lato stretto).
_RX_WIN_ESAME_POSTURA = re.compile(
    r"(?i)(?:pi[uù]\s+(?:alt|bass)|valgism|\bcifos|lordos|verticalit|"
    r"palpaz|\btart\b|all['\u2019]esame)"
)
# Imaging / cue di manovra in seduta: scartano anche allegati lemma+lato stretti.
_RX_WIN_IMAGING_MANOVRA = re.compile(
    r"(?i)(?:risonanz|\btomograf|\brm\b|\btac\b|\brx\b|radiograf|"
    r"deve\s+(?:essere|spingere)|stendiamo|tendere\s+il|"
    r"allungare\s+il|distensione\s+del)"
)

# Anatomie tipiche che possono “rubare” un marker di lato nella stessa finestra.
_RX_ANAT_ANY_FOR_LAT = re.compile(
    r"(?i)\b(?P<a>"
    r"spall\w*|ginocch\w*|anc\w*|bracci\w*|gamb\w*|man[oi]|pied\w*|"
    r"lomb\w*|cervical\w*|\bcollo\b|\bcapo\b|gomit\w*|pols\w*|cavigl\w*|"
    r"mascell\w*|mandibol\w*"
    r")\b"
)

_DOMAIN_LATO_TOKEN_RX: Dict[str, str] = {
    "spalla": r"(?i)\bspall\w*",
    "ginocchio": r"(?i)\bginocchi\w*",
    "piede": r"(?i)\b(?:piede|piedi|alluc\w*)\b",
    "mano": r"(?i)\bman[oi]\b",
    "anca": r"(?i)\banca\b",
    "cervicale": r"(?i)\b(?:collo|cervical\w*)\b",
    "lombare": r"(?i)\b(?:lomb\w*|schiena)\b",
}

_RX_LEMMA_PIU_BILAT = re.compile(
    r"(?i)(?P<lem>spalle|spalla|braccia|braccio|scapole|scapola|"
    r"ginocchia|ginocchio|gambe|gamba|caviglie|caviglia|"
    r"gomiti|gomito|polsi|polso|cervicale|mani|mano|piedi|piede|anca)"
    r"\s+bilateral(?:e|i)\b"
)


def _norm_side_token(tok: str) -> str:
    t = str(tok or "").lower()
    if t.startswith("sinistr") or t == "sx":
        return "sinistra"
    if t.startswith("destr") or t == "dx":
        return "destra"
    return ""


def _lat_marker_owned_by_other_anatomy(
    tr: str,
    *,
    lat_abs: int,
    token_start: int,
    token_end: int,
) -> bool:
    """True se il marker di lato è più vicino a un'altra anatomia del token target.

    Evita «RM cervicale spalla sinistra» → cervicale=sinistra, o
    «spalla destra … cifosi … collo» → collo=destra.
    """
    tok_mid = (token_start + token_end) // 2
    d_tok = abs(lat_abs - tok_mid)
    lo = max(0, lat_abs - 45)
    hi = min(len(tr), lat_abs + 45)
    for am in _RX_ANAT_ANY_FOR_LAT.finditer(tr, lo, hi):
        if am.start() < token_end and am.end() > token_start:
            continue
        a_mid = (am.start() + am.end()) // 2
        if abs(lat_abs - a_mid) + 2 < d_tok:
            return True
    return False


def _tight_lat_glued_to_token(tr: str, m: re.Match) -> str:
    """Lato immediatamente allegato al lemma (es. «ginocchio sinistro»), o ''."""
    glued = tr[max(0, m.start() - 16) : min(len(tr), m.end() + 20)]
    if _RX_LAT_LISTING_NO_CONJ.search(glued):
        return ""
    if _RX_LAT_BILAT_WORD.search(glued) or _RX_LAT_BILAT_CONJ.search(glued):
        return ""
    after = tr[m.end() : min(len(tr), m.end() + 18)]
    am = re.match(r"(?i)\s+(destr[oaie]|sinistr[oaie]|dx|sx)\b", after)
    if am:
        return _norm_side_token(am.group(1))
    before = tr[max(0, m.start() - 18) : m.start()]
    bm = re.search(r"(?i)\b(destr[oaie]|sinistr[oaie]|dx|sx)\s+$", before)
    if bm:
        return _norm_side_token(bm.group(1))
    return ""


def _lato_vicino(text: str, token_rx: str, *, window: int = 55) -> str:
    """
    Ritorna 'destra'/'sinistra' se un solo lato è il più vicino al token.

    Priorità: allegato stretto lemma+lato (evidence forte). Poi finestra larga
    con filtri imaging/postura e ownership cross-anatomia. Listing ASR e
    bilaterale esplicito non contano.
    """
    tr = str(text or "")
    counts = {"destra": 0, "sinistra": 0}
    tight_counts = {"destra": 0, "sinistra": 0}
    for m in re.finditer(token_rx, tr, flags=re.I):
        glued = tr[max(0, m.start() - 12) : min(len(tr), m.end() + 28)]
        if _RX_LAT_LISTING_NO_CONJ.search(glued):
            continue
        if _RX_LAT_BILAT_WORD.search(glued) or _RX_LAT_BILAT_CONJ.search(glued):
            continue
        near = tr[max(0, m.start() - 48) : min(len(tr), m.end() + 48)]
        # Imaging/manovra: scarta sempre (anche tight)
        if _RX_WIN_IMAGING_MANOVRA.search(near):
            continue

        # Postura/esame (es. «spalla destra più alta»): mai come lato HPI,
        # neanche se lemma+lato sono “stretti”.
        if _RX_WIN_ESAME_POSTURA.search(near):
            continue

        tight = _tight_lat_glued_to_token(tr, m)
        if tight:
            tight_counts[tight] += 1
            counts[tight] += 1
            continue
        a = max(0, m.start() - window)
        b = min(len(tr), m.end() + window)
        win = tr[a:b]
        mid = ((m.start() + m.end()) // 2) - a
        best = ""
        best_d = 10**9
        best_abs = -1
        for lm in _RX_LATO_ANY.finditer(win):
            lat = _norm_side_token(lm.group("s") or "")
            if not lat:
                continue
            dist = abs(lm.start() - mid)
            if dist < best_d:
                best_d = dist
                best = lat
                best_abs = a + lm.start()
        if not best or best_abs < 0:
            continue
        if _lat_marker_owned_by_other_anatomy(
            tr,
            lat_abs=best_abs,
            token_start=m.start(),
            token_end=m.end(),
        ):
            continue
        counts[best] += 1

    # Se ci sono allegati stretti discordanti → non inventare
    if tight_counts["destra"] and tight_counts["sinistra"]:
        if tight_counts["sinistra"] >= 2 * max(1, tight_counts["destra"]):
            return "sinistra"
        if tight_counts["destra"] >= 2 * max(1, tight_counts["sinistra"]):
            return "destra"
        return ""
    if counts["destra"] and not counts["sinistra"]:
        return "destra"
    if counts["sinistra"] and not counts["destra"]:
        return "sinistra"
    # Maggioranza evidenziata (es. molte «spalla SX» vs un reperto DX residuo)
    if counts["sinistra"] >= 2 and counts["sinistra"] >= 2 * max(1, counts["destra"]):
        return "sinistra"
    if counts["destra"] >= 2 and counts["destra"] >= 2 * max(1, counts["sinistra"]):
        return "destra"
    return ""


def lato_dominio_unilaterale_da_grezzo(
    transcript: str,
    domain: str,
    *,
    window: int = 80,
) -> str:
    """Lato univoco evidence-gated per un dominio inventario (mai 'bilaterale')."""
    rx = _DOMAIN_LATO_TOKEN_RX.get(str(domain or "").strip().lower())
    if not rx:
        return ""
    return _lato_vicino(transcript, rx, window=window)


def lato_dominio_ambiguo_da_grezzo(
    transcript: str,
    domain: str,
    *,
    window: int = 80,
) -> bool:
    """True se lemma+lato stretti dx e sx coesistono senza maggioranza chiara."""
    rx = _DOMAIN_LATO_TOKEN_RX.get(str(domain or "").strip().lower())
    if not rx:
        return False
    tr = str(transcript or "")
    tight = {"destra": 0, "sinistra": 0}
    for m in re.finditer(rx, tr, flags=re.I):
        near = tr[max(0, m.start() - 48) : min(len(tr), m.end() + 48)]
        if _RX_WIN_IMAGING_MANOVRA.search(near):
            continue
        tlat = _tight_lat_glued_to_token(tr, m)
        if tlat:
            tight[tlat] += 1
    if tight["destra"] and tight["sinistra"]:
        if tight["sinistra"] >= 2 * max(1, tight["destra"]):
            return False
        if tight["destra"] >= 2 * max(1, tight["sinistra"]):
            return False
        return True
    return False


def grezzo_attesta_bilaterale_lemma(
    transcript: str,
    token_rx: str,
    *,
    window: int = 40,
) -> bool:
    """True solo con marker esplicito incollato al lemma (non listing ASR)."""
    del window  # attestation uses a tight glued window
    tr = str(transcript or "")
    if not tr or not token_rx:
        return False
    for m in re.finditer(token_rx, tr, flags=re.I):
        glued = tr[max(0, m.start() - 24) : min(len(tr), m.end() + 40)]
        exam_loc = tr[max(0, m.start() - 48) : min(len(tr), m.end() + 48)]
        if _RX_WIN_ESAME_POSTURA.search(exam_loc) or _RX_WIN_IMAGING_MANOVRA.search(
            exam_loc
        ):
            continue
        if _RX_LAT_LISTING_NO_CONJ.search(glued) and not _RX_LAT_BILAT_WORD.search(
            glued
        ):
            continue
        if _RX_LAT_BILAT_ATTEST.search(glued) or _RX_LAT_BILAT_CONJ.search(glued):
            return True
    return False


def _agg_lato_per_lemma(lemma: str, lato: str) -> str:
    tok = str(lemma or "").lower()
    want_l = lato == "sinistra"
    if re.search(
        r"(?i)(?:spall|scapol|gamb|anc|man[oi]|cavigli|cervical)", tok
    ) and not re.search(r"(?i)^bracc", tok):
        return "sinistra" if want_l else "destra"
    return "sinistro" if want_l else "destro"


def _lemma_singolare(lemma: str) -> str:
    t = str(lemma or "")
    low = t.lower()
    repl = (
        ("spalle", "spalla"),
        ("braccia", "braccio"),
        ("ginocchia", "ginocchio"),
        ("scapole", "scapola"),
        ("gambe", "gamba"),
        ("anche", "anca"),
        ("mani", "mano"),
        ("piedi", "piede"),
        ("caviglie", "caviglia"),
        ("gomiti", "gomito"),
        ("polsi", "polso"),
    )
    for a, b in repl:
        if low == a:
            return b if t.islower() else (b[0].upper() + b[1:] if t[0].isupper() else b)
    return t


def _token_rx_da_lemma(lemma: str) -> str:
    low = str(lemma or "").lower()
    for key, rx in _DOMAIN_LATO_TOKEN_RX.items():
        if key[:4] in low or low.startswith(key[:4]):
            return rx
    if low.startswith("bracc"):
        return r"(?i)\bbracc\w*"
    if low.startswith("scapol"):
        return r"(?i)\bscapol\w*"
    if low.startswith("gamb"):
        return r"(?i)\bgamb[ae]\b"
    if low.startswith("cavigl"):
        return r"(?i)\bcavigli\w*"
    if low.startswith("gomit"):
        return r"(?i)\bgomit\w*"
    if low.startswith("pols"):
        return r"(?i)\bpolsi?\b"
    return rf"(?i)\b{re.escape(low)}\w*"


def correggi_bilaterale_non_attestato(text: str, transcript: str) -> str:
    """
    Se S/APR dicono «X bilaterale» ma il grezzo ha un solo lato in finestra
    (o nessun marker bilaterale), corregge a quel lato o toglie «bilaterale».
    Non inventa lati; non tocca ernie/referti con bilaterale esplicito.
    """
    s = str(text or "")
    tr = str(transcript or "")
    if not s or not tr or not re.search(r"(?i)\bbilater", s):
        return s

    def _repl(m: re.Match) -> str:
        lem = m.group("lem") or ""
        rx = _token_rx_da_lemma(lem)
        if grezzo_attesta_bilaterale_lemma(tr, rx, window=80):
            return m.group(0)
        lato = _lato_vicino(tr, rx, window=80)
        if lato:
            return f"{_lemma_singolare(lem)} {_agg_lato_per_lemma(lem, lato)}"
        return _lemma_singolare(lem)

    return _RX_LEMMA_PIU_BILAT.sub(_repl, s)


_RX_APR_REPERTO_ESAME = re.compile(
    r"(?i)(?:"
    r"\bvalgismo\b|"
    r"angolo\s+di\s+valgism|"
    r"spall\w*.{0,48}pi[uù]\s+(?:alt|bass)|"
    r"pi[uù]\s+(?:alt|bass)\w*.{0,36}spall|"
    r"\btart\b|"
    r"\bpalpazion|"
    r"all['\u2019]esame"
    r")"
)


def _e_reperto_esame_in_apr_atom(atom: str) -> bool:
    """True se il bullet APR è un reperto d'esame (O), non anamnesi remota."""
    t = re.sub(r"\s+", " ", str(atom or "").strip()).strip(" -•*;,.")
    if not t or not _RX_APR_REPERTO_ESAME.search(t):
        return False
    if re.search(
        r"(?i)\b(?:intervent|operat|chirurg|protesi|frattur|anni\s+fa)\b",
        t,
    ):
        return False
    return True


def _domain_da_blob_codice(blob: str) -> str:
    """Dominio anatomico tipico da testo codice (spalla/ginocchio/…)."""
    t = str(blob or "")
    if not t:
        return ""
    for key, rx in _DOMAIN_LATO_TOKEN_RX.items():
        if re.search(rx, t, flags=re.I):
            return key
    if re.search(r"(?i)\bbracc\w*", t):
        return "spalla"
    if re.search(r"(?i)\bscapol\w*", t):
        return "spalla"
    return ""


def _lato_unilaterale_da_testo(blob: str) -> str:
    """'sinistra'|'destra'|'' se il testo ha un solo lato (non bilaterale)."""
    t = str(blob or "")
    if not t:
        return ""
    # Ignora token «bilaterale» residui (es. testo_originale non ancora allineato).
    t = re.sub(r"(?i)\bbilater\w*", " ", t)
    has_sx = bool(re.search(r"(?i)\b(?:sinistr[oaie]|sx)\b", t))
    has_dx = bool(re.search(r"(?i)\b(?:destr[oaie]|dx)\b", t))
    if has_sx and not has_dx:
        return "sinistra"
    if has_dx and not has_sx:
        return "destra"
    return ""


def correggi_bilaterale_in_codici(
    codici: Any,
    transcript: str,
) -> int:
    """
    Se un codice ha ``lato/lateralita=bilaterale`` (o testo «X bilaterale») ma il
    grezzo non attesta bilaterale sul lemma, allinea al lato unilaterale
    evidence-gated (label o grezzo). Non inventa lati; non tocca bilaterale vero.

    Ritorna n. campi/righe modificati. Usato da Smart griglia + motori corpus.
    """
    if not isinstance(codici, list):
        return 0
    tr = str(transcript or "").strip()
    if not tr:
        return 0
    n = 0
    text_keys = (
        "condizione",
        "descrizione_codice",
        "descrizione",
        "motivazione",
        "termine_who_operatore",
        "testo_originale",
        "concetto_normalizzato",
    )
    for c in codici:
        if not isinstance(c, dict):
            continue
        for key in text_keys:
            raw = c.get(key)
            if not raw or not re.search(r"(?i)\bbilater", str(raw)):
                continue
            fixed = correggi_bilaterale_non_attestato(str(raw), tr)
            if fixed != str(raw):
                c[key] = fixed
                n += 1

        lato_raw = str(c.get("lato") or c.get("lateralita") or "").strip().lower()
        if not lato_raw.startswith("bilat"):
            continue

        blob = " ".join(str(c.get(k) or "") for k in text_keys)
        for extra in (
            "localizzazione_distretto",
            "regione_anatomica",
            "distretto",
        ):
            blob = f"{blob} {c.get(extra) or ''}"
        domain = _domain_da_blob_codice(blob)
        if not domain:
            # Distretto esplicito senza lemma in label (es. solo «spalla» in meta).
            meta = str(
                c.get("localizzazione_distretto")
                or c.get("regione_anatomica")
                or c.get("distretto")
                or ""
            ).lower()
            domain = _domain_da_blob_codice(meta)
        rx = _DOMAIN_LATO_TOKEN_RX.get(domain or "")
        if rx and grezzo_attesta_bilaterale_lemma(tr, rx, window=80):
            continue

        want = _lato_unilaterale_da_testo(blob)
        if not want and rx:
            want = _lato_vicino(tr, rx, window=80)
        if not want:
            # Bilaterale non attestato e nessun lato univoco → togli il campo
            # (meglio «non specificato» in UI che bilaterale inventato).
            c.pop("lato", None)
            c.pop("lateralita", None)
            if c.get("lato_operatore"):
                c.pop("lato_operatore", None)
            n += 1
            continue

        c["lato"] = want
        c["lateralita"] = want
        # Override di bilaterale non attestato (anche se griglia aveva marcato operatore).
        if c.get("lato_operatore"):
            c.pop("lato_operatore", None)
        n += 1
    return n


def applica_laterality_apr_s_guard(soap: Dict[str, Any], transcript: str) -> int:
    """
    Post-process sottrattivo/evidence-gated su S + codici Smart: laterality + APR.

    Ritorna n. campi modificati. No-op se manca grezzo.
    """
    if not isinstance(soap, dict):
        return 0
    tr = str(transcript or soap.get("_trascrizione_riferimento") or "").strip()
    if not tr:
        return 0
    n = 0
    sub = soap.get("subjective")
    if isinstance(sub, dict):
        ds = str(sub.get("descrizione_sintomi") or "")
        ds2 = correggi_bilaterale_non_attestato(ds, tr)
        if ds2 != ds:
            sub["descrizione_sintomi"] = ds2
            n += 1
        sc = str(sub.get("storia_clinica") or "")
        if sc.strip():
            kept: List[str] = []
            changed_sc = False
            for ln in sc.replace("\r\n", "\n").split("\n"):
                raw = str(ln or "")
                st = raw.strip()
                if not st:
                    kept.append(raw)
                    continue
                core = re.sub(r"^[-•*]\s*", "", st).strip()
                if _e_reperto_esame_in_apr_atom(core):
                    changed_sc = True
                    continue
                core2 = correggi_bilaterale_non_attestato(core, tr)
                if core2 != core:
                    changed_sc = True
                    bullet = bool(re.match(r"^[-•*]\s+", st))
                    kept.append(f"- {core2}" if bullet else core2)
                else:
                    kept.append(raw)
            if changed_sc:
                sub["storia_clinica"] = "\n".join(kept).strip()
                n += 1

    # Codici Smart / assessment: stesso gate (ASR «destra sinistra» ≠ bilaterale).
    code_lists: List[Any] = []
    if isinstance(soap.get("classificazione_icd"), list):
        code_lists.append(soap["classificazione_icd"])
    if isinstance(soap.get("codici"), list):
        code_lists.append(soap["codici"])
    ass = soap.get("assessment")
    if isinstance(ass, dict) and isinstance(ass.get("codici"), list):
        code_lists.append(ass["codici"])
    for lst in code_lists:
        n += correggi_bilaterale_in_codici(lst, tr)
    return n


def _fans_senza_recupero_da_grezzo(transcript: str) -> bool:
    """
    HPI generale: antinfiammatori/FANS + scarso beneficio / mobilità o dolore non migliorati.
    Corpus-wide; no invent.
    """
    tr = str(transcript or "")
    if not tr or not re.search(r"(?i)(?:antinfiammator|\bfans\b|anti\-?\s*infiammator)", tr):
        return False
    return bool(
        re.search(
            r"(?i)"
            # Farmaco → esito negativo
            r"(?:antinfiammator|\bfans\b|anti\-?\s*infiammator).{0,160}"
            r"(?:movimento.{0,50}ridu|scarso\s+beneficio|senza\s+recupero|"
            r"non\s+(?:ha\s+)?recuper|poco\s+beneficio|poca\s+risposta|"
            r"senza\s+(?:gran\s+)?beneficio|senza\s+miglior|non\s+passa|"
            r"resta\s+limitat|andato\s+sempre\s+pi[uù]|non\s+(?:sono\s+)?servit|"
            r"dolore.{0,40}non\s+passa)|"
            # Esito negativo → farmaco
            r"(?:poca\s+risposta|scarso\s+beneficio|senza\s+(?:gran\s+)?beneficio|"
            r"senza\s+recupero).{0,60}(?:antinfiammator|\bfans\b)|"
            # Uso FANS ancora / al bisogno con sintomo persistente nelle vicinanze
            r"(?:preso|assunt\w*|usa(?:no)?\s+ancora)\s+(?:degli?\s+)?"
            r"(?:antinfiammator|\bfans\b)",
            tr,
        )
    )


# Marker anatomici corpus-general per snippet narrativa paziente (no nomi/cliniche).
_DOMAIN_SNIPPET_MARKERS: Dict[str, str] = {
    "cervicale": r"(?i)\b(?:collo|cervical\w*)\b",
    "lombare": r"(?i)\b(?:lomb\w*|schiena)\b",
    "voce": r"(?i)\b(?:voce|lingua|doppiator\w*|fonazion\w*|parlat\w*)\b",
    "masticazione": r"(?i)\b(?:mastic\w*|mandibol\w*|mascell\w*|\batm\b)\b",
    "mandibolare": r"(?i)\b(?:mastic\w*|mandibol\w*|mascell\w*|brux|digrign|grign)\b",
    "ginocchio": r"(?i)\bginocch\w*\b",
    "coscia": r"(?i)\b(?:coscia|crural\w*)\b",
}

_RX_TERAPISTA_SNIP = re.compile(
    r"(?i)\b(?:"
    r"terapist\w*|all['\u2019]?esame|palpaz\w*|\btart\b|proviamo|faccio\s+io|"
    r"manovr\w*|obiettiv\w*|grado\s*[0-3]|\brom\b|test\s+di|"
    r"quando\s+lei\s+mi\s+sta"  # sensazione in seduta → non HPI S
    r")\b"
)

# Taglia code multi-dominio nello stesso enunciato ASR (un dominio = uno snippet).
_CROSS_DOMAIN_CUT: Dict[str, str] = {
    "cervicale": (
        r"(?i)\s+(?:e\s+)?(?:fastidio\s+alla\s+)?(?:mandibol|mascell|mastic|"
        r"voce|lingua|lomb\w*|ginocch|spall)"
    ),
    "lombare": (
        r"(?i)\s+(?:e\s+)?(?:cervical|collo|mandibol|mastic|voce|ginocch|spall)"
    ),
    "masticazione": (
        r"(?i)\s+(?:e\s+)?(?:la\s+)?(?:voce|lingua|cervical|collo|lomb\w*|ginocch)"
    ),
    "voce": (
        r"(?i)\s+(?:e\s+)?(?:mandibol|mastic|cervical|collo|lomb\w*|ginocch|"
        r"dolor\w*\s+cervical)"
    ),
    "ginocchio": (
        r"(?i)\s+(?:e\s+)?(?:lomb\w*|cervical|mandibol|voce|spall)"
    ),
}

_RX_STUB_SINTOMO = re.compile(
    r"(?i)^(?:"
    r"(?:dolore|fastidio)(?:/(?:fastidio|dolore|difficolt[aà]|alterazione))?"
    r"(?:\s+(?:cervicale|dorso-?lombare|alla\s+\w+|di\s+voce\s+o\s+lingua"
    r"|nella\s+masticazione))?|"
    r"(?:dolore|fastidio)\s+(?:cervicale|dorso-?lombare)\s+riferito"
    r")\.?$"
)


def voce_sintomo_e_stub(text: str) -> bool:
    """True se la voce/HPI è telegraph stub (anti-stub upgrade candidate)."""
    s = re.sub(r"\s+", " ", str(text or "").strip()).rstrip(".")
    if not s:
        return True
    if len(s) < 40:
        return True
    if _RX_STUB_SINTOMO.match(s):
        return True
    if re.match(r"(?i)^(dolore|fastidio)/", s) and len(s) < 70:
        return True
    return False


# ASR chatter that must not glue into Motivo / inventario lines (corpus-general).
_RX_ASR_CHATTER_SNIP = re.compile(
    r"(?i)\b(?:"
    r"diciamo|eccetera|qua\s+ho\s+dovuto|mandare\s+cose|"
    r"identico\s+mai|in\s+vita\s+mia\s+che\s+[eè]|roma\s+qua|"
    r"quindi\s+diciamo|le\s+passo|ti\s+spiego|facciamo\s+un|"
    r"buttami|fai\s+conto|come\s+vedi"
    r")\b"
)


def snippet_e_asr_chatter(text: str) -> bool:
    """True se lo snippet sembra dialogo/logistica ASR, non HPI clinico."""
    s = str(text or "").strip()
    if not s:
        return False
    if _RX_ASR_CHATTER_SNIP.search(s):
        return True
    try:
        from core.soap_extract_quality import testo_e_dump_dialogo_asr_s

        if testo_e_dump_dialogo_asr_s(s):
            return True
    except Exception:
        pass
    return False


def frase_motivo_dominio_minima(transcript: str, domain: str) -> str:
    """
    Frase Motivo corta evidence-gated per un dominio (no ASR dump).

    Usata come rete di sicurezza quando la patch inventario è contaminata
    o assente: append Motivo senza inventare.
    """
    tr = _clean_transcript(transcript)
    key = _norm_domain_snippet_key(domain)
    if not tr or not key:
        return ""
    try:
        from core.soap_extract_quality import (
            _frase_cervicale_da_grezzo,
            _frase_spalla_da_grezzo,
            _frase_brux_o_masticazione_da_grezzo,
        )

        if key == "cervicale":
            fr = _frase_cervicale_da_grezzo(tr) or ""
            fr = re.sub(r"(?i)^riferisce\s+inoltre\s+", "", fr).strip()
            if fr:
                return fr[0].upper() + fr[1:]
            return "Dolore/fastidio cervicale."
        if key == "spalla":
            fr = _frase_spalla_da_grezzo(tr) or ""
            fr = re.sub(r"(?i)^riferisce\s+inoltre\s+", "", fr).strip()
            if fr:
                return fr[0].upper() + fr[1:]
            lato = lato_dominio_unilaterale_da_grezzo(tr, "spalla") or ""
            lab = f"Fastidio/dolore alla spalla{(' ' + lato) if lato else ''}."
            return lab[0].upper() + lab[1:]
        if key in ("masticazione", "mandibolare"):
            fr = _frase_brux_o_masticazione_da_grezzo(tr) or ""
            fr = re.sub(
                r"(?i)^(?:riferisce|il\s+familiare\s+segnala)\s+",
                "",
                fr,
            ).strip()
            if fr:
                return fr[0].upper() + fr[1:]
            return "Fastidio/difficoltà nella masticazione."
    except Exception:
        pass
    if key == "lombare":
        pezzi = ["Dolore dorso-lombare riferito"]
        if re.search(
            r"(?i)estension\w*.{0,80}(?:benefic|ridurre|allevi|meglio|fa\s+per)|"
            r"(?:benefic|allevi|meglio).{0,60}estension",
            tr,
        ):
            pezzi.append("migliora in estensione")
        out = ", ".join(pezzi)
        return out if out.endswith(".") else out + "."
    if key == "ginocchio":
        lato = lato_dominio_unilaterale_da_grezzo(tr, "ginocchio") or ""
        lab = (
            f"Al ginocchio{(' ' + lato) if lato else ''} persiste "
            "un fastidio/dolorabilità residua."
        )
        return lab
    if key == "piede":
        return "Fastidio/dolore al piede."
    if key == "mano":
        return "Parestesia/addormentamento della mano."
    if key == "anca":
        lato = lato_dominio_unilaterale_da_grezzo(tr, "anca") or ""
        return f"Fastidio/dolore all'anca{(' ' + lato) if lato else ''}."
    if key == "voce":
        return "Fastidio/alterazione di voce o lingua."
    return ""


def _norm_domain_snippet_key(domain: str) -> str:
    key = re.sub(r"\s+", " ", str(domain or "").strip().lower())
    if key.startswith("cerv") or key in ("collo", "neck"):
        return "cervicale"
    if key.startswith("lomb") or key in ("schiena", "dorso-lombare", "dorsolombare"):
        return "lombare"
    if key.startswith(("mast", "mandib", "atm", "brux")) or "mascell" in key:
        return "masticazione"
    if key.startswith(("voce", "lingua", "doppi", "fonaz")):
        return "voce"
    if key.startswith("ginocch"):
        return "ginocchio"
    return key


# Marker anatomici per finestra durata HPI (corpus-general)
_DOMAIN_DURATA_MARKERS: Dict[str, re.Pattern[str]] = {
    "cervicale": re.compile(r"(?i)\b(?:cervical\w*|\bcoll[oi]\b|\bcapo\b)\b"),
    "lombare": re.compile(
        r"(?i)\b(?:lomb\w*|dorso[\s\-]?lomb\w*|mal\s+di\s+schiena|\bschiena\b)\b"
    ),
    "ginocchio": re.compile(r"(?i)\bginocch\w*\b"),
    "spalla": re.compile(r"(?i)\bspall\w*\b"),
    "masticazione": re.compile(
        r"(?i)\b(?:mastic\w*|mandibol\w*|mascell\w*|\batm\b|brux|bite|lingua)\b"
    ),
    "voce": re.compile(r"(?i)\b(?:voce|lingua|fonaz|doppiator)\b"),
}

# Contesti che NON sono durata di sintomo attuale
_RX_DURATA_CONTENUTO_SPURIO = re.compile(
    r"(?i)("
    r"(?:tra|fra)\s+(?:circa\s+)?(?:un|una|1|due|tre|\d+)\s*mes|"
    r"rivedr\w*.{0,40}mes|mesett\w*|orientativ\w*.{0,40}mes|"
    r"follow[\s\-]?up.{0,40}mes|ci\s+vediamo.{0,40}mes|"
    r"(?:\d+|tre|3|un|una)\s*mes[ei]?\s+di\s+riabilitaz|"
    r"riabilitaz\w*.{0,50}(?:braccio|mano|ulnare|spalla)|"
    r"(?:braccio|mano|ulnare).{0,50}riabilitaz|"
    r"ultimo\s+mese\s+e\s+mezzo|cinque\s+sedute|"
    r"gesto\s+un\s+mese|mamma\s+mi\s+metteva|"  # aneddoto frattura da bambino
    r"causa\s+due\s+anni"  # tempi causa assicurativa
    r")"
)

_RX_DURATA_HPI = re.compile(
    r"(?i)"
    # Prima le forme lunghe (evita «da un anno» dentro «da un anno e mezzo»)
    r"\b(?P<d2>"
    r"da\s+(?:circa\s+)?(?:un['\u2019]?\s*)?anno\s+e\s+mezzo|"
    r"(?:un['\u2019]?\s*)?anno\s+e\s+mezzo|"
    r"quasi\s+(?:un|1)\s+mese|(?:circa\s+)?(?:un|1)\s+mese"
    r")\b|"
    r"\bda\s+(?:quasi\s+|circa\s+)?"
    r"(?P<n>\d+|un|una|due|tre|quattro|cinque|sei|sette|otto|nove|dieci|"
    r"qualche)\s+"
    r"(?P<u>giorn\w*|settiman\w*|mes[ei]|ann[oi])\b"
)


def _contesto_durata_spurio(window: str) -> bool:
    return bool(_RX_DURATA_CONTENUTO_SPURIO.search(str(window or "")))


def _format_durata_match(m: re.Match[str]) -> str:
    if m.groupdict().get("d2"):
        raw = m.group("d2").lower().strip()
        if "quasi" in raw:
            return "quasi un mese"
        if "anno" in raw:
            return "circa un anno e mezzo"
        return "circa un mese"
    n_raw = (m.group("n") or "").lower()
    u_raw = (m.group("u") or "").lower()
    if u_raw.startswith("giorn"):
        unit = "giorni" if n_raw not in ("un", "una", "1") else "giorno"
    elif u_raw.startswith("settiman"):
        unit = "settimane" if n_raw not in ("un", "una", "1") else "settimana"
    elif u_raw.startswith("mes"):
        unit = "mesi" if n_raw not in ("un", "una", "1") else "mese"
    else:
        unit = "anni" if n_raw not in ("un", "una", "1") else "anno"
    if n_raw == "qualche":
        return f"da qualche {unit if unit != 'mese' else 'mesi'}"
    if n_raw in ("un", "una"):
        return f"da un {unit if unit != 'mesi' else 'mese'}"
    return f"da {n_raw} {unit}"


def durata_hpi_per_dominio(transcript: str, domain: str) -> Optional[str]:
    """
    Durata HPI solo se attestata in finestra del dominio e non in contesto spurio
    (follow-up, riabilitazione di altro distretto, aneddoti).
    """
    tr = _clean_transcript(transcript)
    if len(tr) < 40:
        return None
    key = _norm_domain_snippet_key(domain)
    rx = _DOMAIN_DURATA_MARKERS.get(key)
    if not rx:
        return None
    for mdom in re.finditer(rx, tr):
        win = tr[max(0, mdom.start() - 100) : min(len(tr), mdom.end() + 140)]
        if _contesto_durata_spurio(win):
            continue
        md = _RX_DURATA_HPI.search(win)
        if not md:
            continue
        sub = win[max(0, md.start() - 50) : md.end() + 50]
        if _contesto_durata_spurio(sub):
            continue
        out = _format_durata_match(md)
        out = re.sub(r"(?i)^da\s+da\s+", "da ", out.strip())
        if out.startswith("da "):
            return out
        return f"da {out}"
    return None


def onset_post_incidente_da_grezzo(transcript: str) -> Optional[str]:
    """Onset temporale dell'incidente se attestato (es. due anni fa)."""
    tr = _clean_transcript(transcript)
    if not re.search(r"(?i)\bincident", tr):
        return None
    if re.search(
        r"(?i)(?:due|2)\s+anni\s+fa.{0,120}incident|"
        r"incident.{0,120}(?:due|2)\s+anni\s+fa|"
        r"(?:sono\s+venuto|motivo).{0,80}(?:due|2)\s+anni\s+fa",
        tr,
    ):
        return "da circa due anni (post-incidente)"
    if re.search(
        r"(?i)(?:maggio\s+2024|maggio).{0,80}incident|"
        r"incident.{0,40}(?:a\s+)?maggio",
        tr,
    ):
        return "dopo incidente (maggio)"
    return "dopo incidente"


def onset_post_manipolazione_da_grezzo(transcript: str) -> Optional[str]:
    """
    Onset HPI post-manipolazione (osteopata/cervicale) se attestato nel grezzo.

    Corpus-general: non inventa sintomi; restituisce frase breve evidence-gated
    solo se il grezzo lega manipolazione a esordio/peggioramento recente.
    """
    tr = _clean_transcript(transcript)
    if not tr:
        return None
    if not re.search(r"(?i)\bmanipolazion\w*\b", tr):
        return None
    # Manipolazione + esito/sintomo temporale (sera stessa, dopo, da allora, peggior…)
    if not re.search(
        r"(?i)"
        r"(?:dopo\s+(?:la\s+|questa\s+)?manipolazion|"
        r"manipolazion\w*.{0,80}(?:sera\s+stessa|da\s+allora|dopodich[eé]|"
        r"peggior|insort|compars|inizi|da\s+quel|"
        r"sballo|instabilit|vertigin|pressione|formicol|cervical)|"
        r"(?:sballo|instabilit|vertigin|formicol|pressione\s+alla\s+testa)"
        r".{0,100}(?:dopo|post)[- ]?manipolaz)",
        tr,
    ):
        return None
    sede = ""
    if re.search(
        r"(?i)manipolazion\w*.{0,40}cervic|cervic\w*.{0,40}manipolaz|"
        r"osteopat\w*.{0,60}cervic",
        tr,
    ):
        sede = " cervicale"
    return f"Onset/peggioramento dopo manipolazione{sede} recente."


def anca_passeggero_compenso_da_grezzo(transcript: str) -> bool:
    """True se l'anca compare come passeggero/compenso ADL, non come motivo dominante."""
    tr = _clean_transcript(transcript)
    if not tr:
        return False
    return bool(
        re.search(
            r"(?i)"
            r"(?:passegger\w*.{0,80}(?:scend|appogg|anca|sinistr|destr)|"
            r"(?:scend\w*\s+dall[a']?\s*(?:auto|macchina)|guidare|macchina|auto)"
            r".{0,100}(?:passegger|anca|appogg)|"
            r"\banca\b.{0,80}passegger|passegger.{0,80}\banca\b)",
            tr,
        )
    )


def frase_anca_passeggero_da_grezzo(transcript: str) -> Optional[str]:
    """
    Frase S breve per anca-passeggero/compenso (no promozione a motivo; no flip operata).

    Non usa lateralità da solo APR/protesi: solo se il grezzo la dà sul gesto ADL.
    """
    tr = _clean_transcript(transcript)
    if not anca_passeggero_compenso_da_grezzo(tr):
        return None
    lato = ""
    # Lato solo se vicino a scendo/appoggio/passeggero (non da «protesi anca sx» remota)
    m = re.search(
        r"(?i)passegger\w*.{0,100}?"
        r"(?:a\s+)?(?P<l>sinistr\w*|destr\w*|\bsx\b|\bdx\b)"
        r".{0,40}(?:appogg|scend|bisogna)|"
        r"(?:a\s+)?(?P<l2>sinistr\w*|destr\w*|\bsx\b|\bdx\b)"
        r".{0,40}(?:appogg|bisogna).{0,60}passegger",
        tr,
    )
    if m:
        raw = (m.group("l") or m.group("l2") or "").lower()
        if raw.startswith("sinistr") or raw == "sx":
            lato = " sinistra"
        elif raw.startswith("destr") or raw == "dx":
            lato = " destra"
    # Voce paziente only — no meta scaffolding («non come motivo dominante»).
    return (
        f"Anca{lato} meno elastica/dolorosa nello scendere dall'auto "
        f"come passeggero."
    )


def strip_durate_non_gate_da_voce(
    voce: str, domain: str, transcript: str
) -> str:
    """Rimuove da voce clausole durata non gated sul dominio (anti cronologia falsa)."""
    t = re.sub(r"\s+", " ", str(voce or "").strip())
    if not t:
        return ""
    allowed = durata_hpi_per_dominio(transcript, domain)
    onset = ""
    key = _norm_domain_snippet_key(domain)
    if key == "cervicale":
        onset = onset_post_incidente_da_grezzo(transcript) or ""

    def _durata_consentita(fragment: str) -> bool:
        low = fragment.lower()
        if allowed and allowed.lower().replace("da ", "") in low:
            return True
        if onset and (
            "due anni" in low
            or "post-incidente" in low
            or (low.strip().startswith("dopo incidente") and "mese" not in low)
        ):
            return True
        return False

    # Inline: togli «da circa un/tre mesi» e simili se non consentiti
    def _sub_dur(m: re.Match[str]) -> str:
        frag = m.group(0)
        if _durata_consentita(frag):
            return frag
        return ""

    t2 = re.sub(
        r"(?i)(?:,\s*|;?\s*)?(?:\bda\s+)?(?:circa\s+)?"
        r"(?:un|una|1|due|tre|\d+)\s+mes[ei]\b\.?",
        _sub_dur,
        t,
    )
    # «circa un mese» senza «da»
    t2 = re.sub(
        r"(?i)(?:,\s*|;?\s*)?\bcirca\s+(?:un|1)\s+mese\b\.?",
        _sub_dur,
        t2,
    )
    if allowed is None and not (onset and "due anni" in (onset or "")):
        # Hard drop residui mese spurî
        t2 = re.sub(
            r"(?i)(?:,\s*|;?\s*)\bda\s+circa\s+(?:un|una|1|tre|3)\s+mes[ei]\b\.?",
            "",
            t2,
        )
    t2 = re.sub(r"\s*;\s*;", "; ", t2)
    t2 = re.sub(r"\s*,\s*,", ",", t2)
    t2 = re.sub(r"\s{2,}", " ", t2).strip(" ;,")
    if t2 and not t2.endswith((".", "!", "?", "…")):
        t2 += "."
    if t2 and t2[0].islower():
        t2 = t2[0].upper() + t2[1:]
    return t2



def snippet_narrativa_paziente_da_grezzo(
    transcript: str,
    domain: str,
    *,
    max_chars: int = 240,
) -> str:
    """
    Estrae 1–2 frasi patient-ish vicine ai marker di dominio (corpus-general).

    Strip speaker labels e cue terapista; non inventa; max ~2 frasi / max_chars.
    """
    tr = _clean_transcript(transcript)
    if len(tr) < 40:
        return ""
    key = _norm_domain_snippet_key(domain)
    rx = _DOMAIN_SNIPPET_MARKERS.get(key)
    if not rx:
        return ""
    chunks: List[str] = []
    seen_c: Set[str] = set()
    for m in re.finditer(rx, tr):
        win = tr[max(0, m.start() - 100) : min(len(tr), m.end() + 160)].strip()
        parts = re.split(r"(?<=[.!?…;])\s+|\n+", win)
        for p in parts:
            p = re.sub(r"\s+", " ", str(p or "")).strip(" ,;")
            p = re.sub(r"(?i)^(paziente|terapista|medico|operatore)\s*:\s*", "", p).strip()
            if len(p) < 28 or len(p) > 220:
                continue
            if _RX_TERAPISTA_SNIP.search(p):
                continue
            if snippet_e_asr_chatter(p):
                continue
            # Dump dialogo/logistica ASR (dischetto, «le passo le immagini», …)
            try:
                from core.soap_extract_quality import (
                    strip_dialogo_asr_da_s_text,
                    testo_e_dump_dialogo_asr_s,
                )

                if testo_e_dump_dialogo_asr_s(p):
                    p2 = strip_dialogo_asr_da_s_text(p)
                    if (
                        not p2
                        or testo_e_dump_dialogo_asr_s(p2)
                        or snippet_e_asr_chatter(p2)
                        or len(p2) < 28
                    ):
                        continue
                    p = p2
            except Exception:
                pass
            if not re.search(rx, p) and not re.search(
                r"(?i)\b(?:dolor|fastid|sento|dopo|quando|mastico|voce|lingua|lavor)\b",
                p,
            ):
                continue
            # Preferisci narrazione (onset/impatto) rispetto a stub telegraph
            if voce_sintomo_e_stub(p) and not re.search(
                r"(?i)\b(?:dopo|incident|notte|lavor|mastico|cibi|digrign)\b", p
            ):
                continue
            # Mantieni lo snippet sul dominio richiesto (no mash): taglia solo code
            # DOPO il marker di dominio (non il prefisso condiviso «dopo incidente»).
            cut_rx = _CROSS_DOMAIN_CUT.get(key)
            md = re.search(rx, p)
            if cut_rx and md:
                tail = p[md.end() :]
                mcut = re.search(cut_rx, tail)
                if mcut and mcut.start() >= 0:
                    # Non usare rstrip('e'): mangerebbe la 'e' di «dolore».
                    p = p[: md.end() + mcut.start()].rstrip(" ,;")
                    p = re.sub(
                        r"(?i)\s+(?:e|ed|o|od|di|da|con|per)\s*$",
                        "",
                        p,
                    ).rstrip(" ,;")
                    if p and not p.endswith((".", "!", "?", "…")):
                        p = p.rstrip() + "."
            if len(p) < 28:
                continue
            k = _norm_key(p)
            if not k or k in seen_c:
                continue
            if any(k[:40] in x or x[:40] in k for x in seen_c):
                continue
            seen_c.add(k)
            chunks.append(p if p.endswith((".", "!", "?", "…")) else p + ".")
            if len(chunks) >= 2:
                break
        if len(chunks) >= 2:
            break
    if not chunks:
        return ""
    out = " ".join(chunks[:2])
    if len(out) > max_chars:
        cut = out[: max_chars - 1].rsplit(" ", 1)[0].rstrip(".,;")
        out = cut + "…"
    return out


def _hpi_fact_gia_coperto(base: str, fact: str) -> bool:
    """
    True se ``fact`` è già espresso in ``base`` (anche con wording leggermente diverso).

    Evita mash «Dolore cervicale notturno…; dolore notturno; limitazione dei
    movimenti del capo» quando la base ha già «notturno» / «limitazione del
    movimento del capo».
    """
    low = re.sub(r"\s+", " ", str(base or "").lower()).strip()
    f = re.sub(r"\s+", " ", str(fact or "").lower()).strip(" .;,")
    if not f:
        return True
    if f in low:
        return True
    # Plurals movimento/movimenti
    f_norm = re.sub(r"\bmovimenti\b", "movimento", f)
    low_norm = re.sub(r"\bmovimenti\b", "movimento", low)
    if f_norm in low_norm:
        return True
    if re.search(r"(?i)notturn|alla\s+notte|di\s+notte", f) and re.search(
        r"(?i)notturn|alla\s+notte|di\s+notte", low
    ):
        return True
    if re.search(
        r"(?i)limitazion\w*|moviment\w*.{0,40}(?:capo|collo|testa)",
        f,
    ) and re.search(
        r"(?i)limitazion\w*.{0,50}(?:capo|collo|testa|moviment)|"
        r"moviment\w*.{0,40}(?:capo|collo|testa|limit)",
        low,
    ):
        return True
    if re.search(r"(?i)dopo\s+incident|post[- ]?incident", f) and re.search(
        r"(?i)incident|post[- ]?incident", low
    ):
        return True
    if re.search(r"(?i)risvegli|mattin", f) and re.search(
        r"(?i)risvegli|mattin", low
    ):
        return True
    return False


def _arricchisci_linea_hpi_anti_stub(
    base: str,
    transcript: str,
    domain: str,
    *,
    extra_facts: Optional[List[str]] = None,
) -> str:
    """Se ``base`` è stub e il grezzo ha modificatori/snippet, produce HPI più ricco."""
    tr = _clean_transcript(transcript)
    facts = [str(x).strip(" ,;") for x in (extra_facts or []) if str(x).strip()]
    snip = snippet_narrativa_paziente_da_grezzo(tr, domain)
    base_s = re.sub(r"\s+", " ", str(base or "").strip())
    if not voce_sintomo_e_stub(base_s) and base_s:
        # Già ricca: append solo fatti attestati mancanti (dedupe semantico)
        add = [f for f in facts if not _hpi_fact_gia_coperto(base_s, f)]
        if not add:
            return base_s
        # Virgola (non «;»): evita che strip ASR spezzi in frasi telegrafiche
        merged = base_s.rstrip(".") + ", " + ", ".join(add)
        return merged if merged.endswith(".") else merged + "."

    # Stub → rebuild da fatti + snippet narrativo
    head_bits: List[str] = []
    if facts:
        for f in facts:
            if not any(_hpi_fact_gia_coperto(b, f) for b in head_bits):
                head_bits.append(f)
    elif base_s:
        head_bits.append(base_s.rstrip("."))

    # Never glue ASR chatter into Motivo/inventario lines.
    if snip and snippet_e_asr_chatter(snip):
        snip = ""
    if snip:
        low_join = " ".join(head_bits).lower()
        if snip.lower()[:48] not in low_join:
            if not head_bits:
                return snip if snip.endswith((".", "!", "?", "…")) else snip + "."
            # Narrazione paziente come corpo; fatti HPI restano in testa
            head_bits.append(snip.rstrip("."))

    if not head_bits and snip and not snippet_e_asr_chatter(snip):
        return snip if snip.endswith((".", "!", "?", "…")) else snip + "."
    if not head_bits:
        return base_s
    out = ", ".join(head_bits)
    if not out.endswith((".", "!", "?", "…")):
        out += "."
    if out and out[0].islower():
        out = out[0].upper() + out[1:]
    return out


def inventario_domini_sintomatici(transcript: str) -> Set[str]:
    """Domini paziente-reported attestati nel grezzo (single pass)."""
    try:
        from core.soap_extract_quality import _inventario_domini_da_grezzo

        base = set(_inventario_domini_da_grezzo(transcript) or [])
    except Exception:
        base = set()
    tr = _clean_transcript(transcript)
    if not tr:
        return base
    if re.search(
        r"(?i)(?:fastidio|difficolt|dolor).{0,80}masticazion|"
        r"masticazion[ei].{0,120}"
        r"(?:cibi\s+duri|panino|morbidi|impiant|dolor|fastid)|"
        r"impianti?.{0,40}mastica|"
        r"(?:mandibol|mascell|atm|temporomandibol).{0,80}"
        r"(?:dolor|fastid|limit|bloc|rigid)|"
        r"(?:dolor|fastid|limit).{0,80}(?:mandibol|mascell|\batm\b)|"
        r"(?:tagli\s+(?:sulla|alla|della)\s+lingua|lingua\s+piena\s+di\s+tagli)|"
        r"\bbite\s+notturno\b|preso\s+il\s+bite|"
        r"mandibol\w*\s+serrat\w*|serrat\w*\s+(?:la\s+)?mandibol|"
        r"mascell\w*\s+serrat\w*",
        tr,
    ):
        base.add("masticazione")
        base.add("mandibolare")
    if re.search(
        r"(?i)(?:addorment\w*.{0,50}mano|mano.{0,50}addorment|"
        r"parestes\w*.{0,40}mano|mano.{0,40}parestes)",
        tr,
    ):
        base.add("mano")
    if re.search(
        r"(?i)(?:dorsato\s+lombare|dorso[\s-]?lombare|dolor\w*.{0,40}lomb|"
        r"lomb\w*.{0,40}dolor|mal\s+di\s+schiena|"
        r"lomb\w*.{0,40}(?:tir\w*|fastid|bloc)|"
        r"(?:tir\w*|fastid).{0,40}lomb)",
        tr,
    ):
        base.add("lombare")
    if re.search(
        r"(?i)\banca\b.{0,80}(?:protesi|operat|intervent|coxartros)|"
        r"(?:protesi|operat|coxartros).{0,80}\banca\b|"
        r"(?:guidare|macchina).{0,80}(?:problem|anca)|"
        r"anca.{0,80}(?:guidare|macchina|problem)",
        tr,
    ):
        base.add("anca")
    # Voce / lingua / professione vocale (doppiatore, parlato) — dominio separato
    if re.search(
        r"(?i)(?:(?:voce|lingua|fonazion|parlat\w*).{0,80}"
        r"(?:problem|limit|dolor|fastid|cambi|alter|dopo|da\s+quando)|"
        r"(?:problem|limit|dolor|fastid|cambi|alter).{0,80}"
        r"(?:voce|lingua|fonazion)|"
        r"\bdoppiator\w*\b|"
        r"(?:lavor\w*|profession).{0,80}(?:voce|parl\w*|doppi)|"
        r"(?:voce|lingua).{0,100}(?:incident|dopo\s+l['\u2019]?incident))",
        tr,
    ):
        base.add("voce")
    # Piede / capsulite MTP (anche senza «dolore» esplicito).
    # Maschera «in piedi» (postura) prima del match anatomia+sintomo.
    tr_piede = re.sub(r"(?i)\bin\s+piedi\b", " ", tr)
    if re.search(
        r"(?i)capsulit\w*.{0,60}(?:pied|dito|mtp|alluce|metatarso)|"
        r"(?:pied|dito|mtp|alluce|metatarso).{0,60}capsulit|"
        r"\b(?:piede|piedi|alluce|plantare)\b.{0,40}"
        r"(?:dolor|fastid|bruciore|infiamm|capsulit)|"
        r"(?:dolor|fastid|bruciore|infiamm|capsulit).{0,40}"
        r"\b(?:piede|piedi|alluce|plantare)\b",
        tr_piede,
    ):
        base.add("piede")
    if attestazione_equitazione_attivita(tr):
        base.add("piede")
        if re.search(r"(?i)\b(?:schiena|lomb\w*)\b", tr):
            base.add("lombare")
    return base


# Concomitanti sistemici / anatomia+sintomo non coperti dai soli distretti MSK.
# Chiavi stabili per gap-fill anti-shrink (non necessariamente domini S_DOMAIN_GAP).
_CONCOMITANTE_COVER_RX: Dict[str, str] = {
    "formicolio": r"(?i)\b(?:formicol\w*|parestes\w*\s+diffus)",
    "sonno_stanchezza": (
        r"(?i)(?:sonno\s+non\s+(?:[eè]\s+)?ristorat|non\s+(?:[eè]\s+)?ristorat\w*"
        r".{0,20}sonno|svegli\w*\s+(?:che\s+sono\s+)?stanc|sensazione\s+di\s+stanchezz|"
        r"rigidit[aà]\s+(?:al\s+)?risvegl|mi\s+sento\s+tutta\s+dura)"
    ),
    "asfissia": r"(?i)\b(?:asfiss\w*|attacco\s+di\s+panico|sensazione\s+di\s+asfiss)",
    "orecchio": r"(?i)(?:vibrazion\w*.{0,40}orecch|orecch\w*.{0,40}vibrazion|rumori?\s+all['\u2019]?orecch)",
    "vertigini": (
        r"(?i)\b(?:vertigin\w*|girament\w*|capogir\w*|acufen\w*)\b"
    ),
    "addome": (
        r"(?i)(?:gonfi\w*.{0,40}(?:pancia|addom|stomaco)|"
        r"(?:pancia|addom|stomaco).{0,40}(?:gonfi|oppress|malessere)|"
        r"oppression\w*\s+(?:addom|gastr)|gonfiore\s+addom|"
        r"sensazione\s+(?:dello\s+|di\s+)?stomaco)"
    ),
    "coccige_fianco": (
        r"(?i)(?:coccig\w*|fianco\s+(?:destro|sinistro)|"
        r"induriment\w*.{0,40}fianco|fianco.{0,40}induriment|"
        r"fitte?\s+(?:lombosacr|al\s+fianco))"
    ),
}


def _sintomo_risolto_in_finestra(win: str) -> bool:
    """True se la finestra nega/risolve il sintomo (non attuale)."""
    # Nota: grezzi ASR possono avere «più»/«lì» corrotti (� / U+FFFD).
    return bool(
        re.search(
            r"(?i)(?:non\s+c['\u2019\u2018`]?ho\s+pi.?\s+avut|"
            r"non\s+(?:ho\s+)?pi[uù\ufffd].?\s+avut|"
            r"da\s+l[iì\ufffd].?\s+non\s+c['\u2019\u2018`]?ho|"
            r"non\s+si\s+(?:[eè]\s+)?pi[uù\ufffd]|risolt\w*|sparit\w*|"
            r"non\s+ricorda\s+altri)",
            win or "",
        )
    )


def inventario_concomitanti_da_grezzo(transcript: str) -> Dict[str, str]:
    """
    Concomitanti evidence-gated (1 frase breve per chiave) dal grezzo.

    Famiglie corpus-general: formicolio, sonno/stanchezza, asfissia (anche
    episodio non ripetuto), orecchio+vibrazione, vertigini/giramenti/acufeni,
    gonfiore/oppressione addome, coccige/fianco con fitte/indurimento.
    Non inventa; no dump ASR.
    """
    tr = _clean_transcript(transcript)
    out: Dict[str, str] = {}
    if len(tr) < 60:
        return out

    # --- Vertigini / giramenti / acufeni (concomitanti sistemici) ---
    vert_matches = list(
        re.finditer(r"(?i)\b(?:vertigin\w*|girament\w*|capogir\w*)\b", tr)
    )
    if vert_matches:
        # Unisci finestre: primo hit + eventuali acufeni/giramenti vicini
        span_lo = max(0, vert_matches[0].start() - 60)
        span_hi = min(len(tr), vert_matches[-1].end() + 160)
        win_v = tr[span_lo:span_hi]
        if not _sintomo_risolto_in_finestra(win_v):
            bits_v: List[str] = []
            if re.search(r"(?i)\bvertigin\w*", win_v):
                bits_v.append("vertigini")
            if re.search(r"(?i)\b(?:girament\w*|capogir\w*)\b", win_v):
                bits_v.append("giramenti")
            if re.search(r"(?i)\bacufen\w*", win_v):
                bits_v.append("acufeni")
            epi = ""
            if re.search(
                r"(?i)(?:episod\w*|anni\s+fa|anno\s+scors|ricorrent)",
                win_v,
            ):
                epi = "episodi di "
            if bits_v:
                head = bits_v[0]
                rest = bits_v[1:]
                phrase = epi + head
                if rest:
                    phrase += " / " + ", ".join(rest)
                out["vertigini"] = (
                    phrase[0].upper() + phrase[1:] + " riferiti."
                )

    # --- Formicolio (oltre parestesia mano già in inventario domini) ---
    m_f = re.search(r"(?i)\bformicol\w*", tr)
    if m_f:
        win = tr[max(0, m_f.start() - 50) : m_f.end() + 80]
        if not _sintomo_risolto_in_finestra(win):
            out["formicolio"] = "Formicolio riferito (anche diffuso / ripreso di recente)."

    # --- Sonno non ristoratore / stanchezza / rigidità al risveglio ---
    bits_sonno: List[str] = []
    if re.search(
        r"(?i)sonno.{0,40}(?:non\s+(?:[eè]\s+)?ristorat|non\s+mi\s+riposa)|"
        r"(?:non\s+(?:[eè]\s+)?ristorat\w*).{0,30}sonno|"
        r"il\s+sonno\s+non\s+(?:[eè]\s+)?ristorat",
        tr,
    ):
        bits_sonno.append("sonno non ristoratore")
    if re.search(
        r"(?i)(?:svegli\w*.{0,40}stanc|sensazione\s+di\s+stanchezz|"
        r"sempre\s+la\s+sensazione\s+di\s+stanchezz)",
        tr,
    ):
        bits_sonno.append("stanchezza al risveglio")
    if re.search(
        r"(?i)(?:rigidit[aà]\s+(?:al\s+)?risvegl|mi\s+sento\s+tutta\s+dura|"
        r"svegli\w*.{0,40}dura)",
        tr,
    ):
        bits_sonno.append("rigidità al risveglio")
    if bits_sonno:
        # Dedup ordine
        seen_b: Set[str] = set()
        ordered = []
        for b in bits_sonno:
            if b not in seen_b:
                seen_b.add(b)
                ordered.append(b)
        out["sonno_stanchezza"] = (
            ordered[0][0].upper()
            + ordered[0][1:]
            + (", " + ", ".join(ordered[1:]) if len(ordered) > 1 else "")
            + "."
        )

    # --- Asfissia / panico: anche episodio non ripetuto (HPI) ---
    asf_matches = list(
        re.finditer(r"(?i)\b(?:asfiss\w*|attacco\s+di\s+panico)\b", tr)
    )
    if asf_matches:
        non_ripetuto = False
        for m_a in asf_matches:
            win = tr[max(0, m_a.start() - 60) : min(len(tr), m_a.end() + 160)]
            if _sintomo_risolto_in_finestra(win) or re.search(
                r"(?i)(?:unico\s+caso|non\s+c['\u2019\u2018`]?ho\s+pi|non\s+ricorda\s+altri)",
                win,
            ):
                non_ripetuto = True
                break
        if non_ripetuto:
            out["asfissia"] = (
                "Episodio di sensazione di asfissia riferito (non ripetuto)."
            )
        else:
            out["asfissia"] = "Sensazione di asfissia riferita."

    # --- Orecchio + vibrazione (anatomia + sintomo) ---
    m_o = re.search(
        r"(?i)(?:vibrazion\w*.{0,50}orecch\w*|orecch\w*.{0,50}vibrazion\w*)",
        tr,
    )
    if m_o:
        win = tr[max(0, m_o.start() - 30) : m_o.end() + 40]
        lato = ""
        if re.search(r"(?i)\bdestr", win):
            lato = " destro"
        elif re.search(r"(?i)\bsinistr", win):
            lato = " sinistro"
        out["orecchio"] = f"Vibrazioni all'orecchio{lato}."

    # --- Addome / pancia / stomaco (gonfiore/oppressione) ---
    if re.search(
        r"(?i)(?:gonfi\w*.{0,40}(?:pancia|addom|stomaco)|"
        r"(?:pancia|addom).{0,40}(?:gonfi|oppress)|"
        r"gonfiore\s+addom|oppression\w*.{0,30}(?:addom|gastr|pancia)|"
        r"sensazione\s+(?:dello\s+|di\s+)?stomaco)",
        tr,
    ):
        out["addome"] = "Sensazione di gonfiore/oppressione addominale riferita."

    # --- Coccige / fianco: trauma o fitte/indurimento residuali ---
    # Se il paziente nega esplicitamente il coccige, preferisci fianco.
    nega_coccige = bool(
        re.search(
            r"(?i)(?:no\s+in\s+realt[aà]|non\s+(?:al\s+)?coccig).{0,40}fianco|"
            r"coccig\w*.{0,60}no\s+in\s+realt",
            tr,
        )
    )
    if re.search(
        r"(?i)(?:induriment\w*.{0,50}fianco|fianco.{0,50}induriment|"
        r"fitte?\s+(?:lombosacr|al\s+fianco)|"
        r"fianco\s+(?:destro|sinistro).{0,80}(?:dolor|fitte|indur|ogni\s+tanto)|"
        r"(?:dolor|fitte|indur).{0,80}fianco\s+(?:destro|sinistro))",
        tr,
    ) or (
        not nega_coccige
        and re.search(
            r"(?i)(?:batter\w*\s+(?:il\s+)?coccig|trauma.{0,40}coccig|"
            r"coccig\w*.{0,40}(?:dolor|fitte|trauma))",
            tr,
        )
    ):
        if nega_coccige or re.search(r"(?i)fianco\s+(?:destro|sinistro)", tr):
            lato_f = " destro" if re.search(r"(?i)fianco\s+destro", tr) else (
                " sinistro" if re.search(r"(?i)fianco\s+sinistro", tr) else ""
            )
            out["coccige_fianco"] = (
                f"Fitte/indurimento al fianco{lato_f} "
                "(esiti trauma, occasionali)."
            )
        else:
            out["coccige_fianco"] = (
                "Fastidio/fitte in sede coccigea riferiti (esiti trauma)."
            )

    return out


def concomitante_coperto_in_testo(key: str, text: str) -> bool:
    """True se la prosa S già attesta il concomitante ``key``."""
    rx = _CONCOMITANTE_COVER_RX.get(str(key or "").strip().lower())
    if not rx:
        return False
    return bool(re.search(rx, str(text or "")))


_RX_EQUITAZIONE_ATTIVITA = re.compile(
    r"(?i)\b(?:"
    r"equitaz\w*|a\s+cavallo|montat\w*\s+(?:\w+\s+){0,5}cavallo|"
    r"cavallo\s+in\s+costume|lezion\w*\s+(?:di\s+)?(?:equitaz|cavallo)"
    r")\b"
)

# Corpus-general: attività/sollecitazione (sport, lavoro fisico, equitazione)
_RX_ATTIVITA_SPORT = re.compile(
    r"(?i)\b(?:"
    r"palestra|allenament\w*|personal\s+trainer|ginnast\w*|"
    r"correr\w*|corsa\b|nuot\w+|squat|sollevamento\s+pesi|attivit[aà]\s+aerobic\w*"
    r")\b"
)
_RX_ATTIVITA_LAVORO_FISICO = re.compile(
    r"(?i)(?:"
    r"lavor\w*.{0,80}(?:fisic\w*|pesant\w*|sollev\w*|carico|in\s+piedi|scatol\w*)|"
    r"sollev\w*.{0,60}(?:lavor\w*|scatol\w*|pesi\b)|"
    r"carico\s+di\s+lavoro|lavoro\s+pesant\w*|turno.{0,60}(?:pesant\w*|fisic\w*)"
    r")"
)

RX_HPI_ATTIVITA_LINE = re.compile(
    r"(?i)\b(?:"
    r"equitaz\w*|lezion\w*\s+(?:di\s+)?equitaz|comand\w*\s+a\s+cavallo|"
    r"palestra|allenament\w*|personal\s+trainer|attivit[aà]\s+(?:sportiv\w*|fisic\w*|aerobic\w*)|"
    r"correr\w*|corsa\b|nuot\w+|sollevamento\s+pesi|"
    r"lavor\w*.{0,40}(?:fisic\w*|pesant\w*|sollev\w*)|sollecitaz\w*\s+(?:da\s+)?(?:lavor\w*|attivit\w*)"
    r")\b"
)


def riga_e_hpi_attivita_sollecitazione(line: str) -> bool:
    """True se la riga è HPI attività/trigger composta (non frammento ASR isolato)."""
    s = str(line or "").strip()
    if len(s) < 40 or not RX_HPI_ATTIVITA_LINE.search(s):
        return False
    return bool(
        re.search(
            r"(?i)\b(?:"
            r"ha\s+svolto|per\s+un\s+ruolo|successivamente|interrott\w*|"
            r"peggior\w*|insorgen\w*|miglior\w*|tranquillit\w*|"
            r"lezion\w*|settiman\w*|durante\s+(?:il\s+)?(?:lavor\w*|turno|allenament\w*)"
            r")\b",
            s,
        )
    )


def attestazione_equitazione_attivita(transcript: str) -> bool:
    """True se il grezzo attesta attività equitazione/cavallo recente (non solo caduta remota)."""
    tr = _clean_transcript(transcript)
    if not tr or not _RX_EQUITAZIONE_ATTIVITA.search(tr):
        return False
    if re.search(r"(?i)cadut\w*\s+da\s+(?:cavallo|gallo)", tr):
        if not re.search(
            r"(?i)(?:montat\w*|cinque\s+volte|due\s+settiman|"
            r"lezion\w*\s+(?:di\s+)?equitaz|equitaz\w*.{0,60}(?:lezion|settiman|volte))",
            tr,
        ):
            return False
    return True


def hpi_equitazione_attivita_da_grezzo(transcript: str) -> str:
    """
    HPI evidence-gated: equitazione/cavallo come sollecitazione attività
    (periodo tranquillità schiena, dolore piede, interruzione, miglioramento fisio).
    Solo fatti attestati in voce paziente — no commenti terapista.
    """
    tr = _clean_transcript(transcript)
    if not attestazione_equitazione_attivita(tr):
        return ""

    if re.search(r"(?i)\b(?:attore|provino|ruolo|scena\s+di)\b", tr):
        head = "Per un ruolo di attore, ha svolto"
    else:
        head = "Ha svolto"

    if re.search(r"(?i)cinque\s+volte\s+a\s+cavallo|montat\w*\s+cinque\s+volte", tr):
        n_txt = "cinque lezioni di equitazione"
    elif re.search(r"(?i)due\s+lezion\w*.{0,50}tre\s+lezion", tr):
        n_txt = "lezioni di equitazione (due e poi tre sedute)"
    else:
        m_n = re.search(
            r"(?i)(?P<n>cinque|quattro|tre|due|\d+)\s+(?:lezion\w*|volte)\b",
            tr,
        )
        n_txt = (
            f"{m_n.group('n')} lezioni di equitazione"
            if m_n
            else "lezioni di equitazione"
        )

    dur = " in circa due settimane" if re.search(r"(?i)\bdue\s+settiman\w*\b", tr) else ""

    clauses: List[str] = [f"{head} {n_txt}{dur}"]

    if re.search(
        r"(?i)(?:buco|periodo)\s+(?:di\s+)?tranquillit\w*|"
        r"tranquillit\w*.{0,60}\b(?:schiena|lomb\w*)\b|"
        r"\b(?:schiena|lomb\w*)\b.{0,80}(?:tranquillit|meglio|lieve)",
        tr,
    ):
        clauses.append(
            "con periodo di maggiore tranquillità per la schiena durante l'attività"
        )

    foot_linked = bool(
        re.search(
            r"(?i)(?:comand\w*\s+a\s+cavallo|"
            r"equitaz\w*.{0,100}(?:piede|alluce)|"
            r"(?:piede|alluce).{0,100}(?:equitaz|cavallo)|"
            r"cavallo.{0,100}(?:piede|alluce)|"
            r"(?:dopo|giorni\s+di)\s+cavallo.{0,80}(?:piede|alluce|fitte|dolore)|"
            r"dolore.{0,50}appoggi\w*)",
            tr,
        )
    )
    if foot_linked:
        foot = "successivamente insorgenza di dolore al piede"
        if re.search(r"(?i)appoggi\w*.{0,50}(?:dolore|male)|dolore.{0,50}appoggi", tr):
            foot += ", anche con appoggio leggero"
        if re.search(r"(?i)comand\w*\s+a\s+cavallo", tr):
            foot += ", che limitava i comandi a cavallo"
        clauses.append(foot)

    if re.search(
        r"(?i)(?:interrott\w*|non\s+(?:ho\s+)?fatto\s+pi[uù].{0,50}cavallo|"
        r"solo\s+fisioterap\w*|senza\s+queste\s+cose|"
        r"ricominciato\s+a\s+fare\s+solo\s+fisioterap)",
        tr,
    ):
        clauses.append("ha interrotto l'equitazione riprendendo la fisioterapia")

    if re.search(
        r"(?i)(?:due\s+(?:volte|sedute)|massagg\w*.{0,60}piede).{0,120}"
        r"(?:miglior|meglio|sta\s+meglio)|"
        r"(?:piede|alluce).{0,100}(?:miglior|meglio).{0,60}"
        r"(?:massagg|fisioterap|sedut)",
        tr,
    ):
        clauses.append(
            "con miglioramento del dolore al piede dopo due sedute di "
            "fisioterapia/massaggio"
        )

    if len(clauses) <= 1:
        return ""

    out = clauses[0]
    for clause in clauses[1:]:
        c = clause.strip()
        if c.startswith(("successivamente", "ha ")):
            out += f"; {c}"
        else:
            out += f", {c}"
    if not out.endswith((".", "!", "?")):
        out += "."
    if out and out[0].islower():
        out = out[0].upper() + out[1:]
    return out


def _hpi_attivita_sport_da_grezzo(tr: str) -> str:
    """HPI evidence-gated: palestra/sport come trigger di sintomo o miglioramento."""
    if not _RX_ATTIVITA_SPORT.search(tr):
        return ""
    if _RX_EQUITAZIONE_ATTIVITA.search(tr):
        return ""

    # Consiglio terapeutico di ginnastica (piano P) ≠ ripresa attività sportiva in S
    if re.search(
        r"(?i)(?:consiglio\s+(?:di\s+)?(?:continuare\s+con\s+)?(?:la\s+)?ginnast|"
        r"continuare\s+con\s+(?:la\s+)?ginnast|"
        r"si\s+chiude\s+la\s+seduta.{0,160}ginnast|"
        r"ginnastica\s+(?:di\s+gruppo|consigliat\w*|posturale(?:\s+di\s+gruppo)?|dolce)|"
        r"continuar\w*\s+con\s+(?:la\s+)?ginnast)",
        tr,
    ):
        if not re.search(
            r"(?i)\b(?:palestra|allenament\w*|corsa\b|correr\w*|nuot\w*|squat|"
            r"personal\s+trainer)\b",
            tr,
        ):
            return ""
    # Solo «ginnastica» senza altri marker sport → non inventare attività sportiva
    if re.search(r"(?i)\bginnast\w*\b", tr) and not re.search(
        r"(?i)\b(?:palestra|allenament\w*|corsa\b|correr\w*|nuot\w*|squat|"
        r"personal\s+trainer|ha\s+ripreso|ripresa\s+(?:dell['\u2019]?\s*)?attivit)\b",
        tr,
    ):
        return ""

    if re.search(r"(?i)\bpalestra\b", tr):
        act = "attività in palestra"
    elif re.search(r"(?i)\bcorsa\b|\bcorrer\w*\b", tr):
        act = "attività di corsa"
    elif re.search(r"(?i)\bnuot\w*\b", tr):
        act = "attività di nuoto"
    elif re.search(r"(?i)\ballenament\w*\b", tr):
        act = "allenamento"
    else:
        act = "attività sportiva"

    m_freq = re.search(
        r"(?i)(?P<n>tre|due|quattro|cinque|\d+)\s+volte\s+(?:a\s+)?settiman\w*",
        tr,
    )
    freq = f" ({m_freq.group('n')} volte a settimana)" if m_freq else ""

    clauses: List[str] = [f"Ha ripreso {act}{freq}"]

    symptom_linked = bool(
        re.search(
            r"(?i)(?:palestra|allenament\w*|corsa|correr\w*|nuot\w*|squat).{0,120}"
            r"(?:dolor\w*|fastid\w*|male|peggior\w*|insorgen\w*|iniziat\w*)|"
            r"(?:dolor\w*|fastid\w*|male|peggior\w*|insorgen\w*|iniziat\w*).{0,120}"
            r"(?:palestra|allenament\w*|corsa|correr\w*|nuot\w*|squat|ginocch|lomb|spalla)|"
            r"(?:durante|mentre).{0,60}(?:squat|corsa|allenament|palestra).{0,80}"
            r"(?:dolor\w*|fastid\w*|male|iniziat\w*)",
            tr,
        )
    )
    if symptom_linked:
        m_sym = re.search(
            r"(?i)(?:dolor\w*|fastid\w*|male).{0,40}"
            r"(?:al\s+)?(?P<s>ginocch\w*|lomb\w*|spalla\w*|schiena|anca\w*)|"
            r"(?P<s2>ginocch\w*|lomb\w*|spalla\w*|anca\w*).{0,60}"
            r"(?:dolor\w*|fastid\w*|male|peggior\w*|insorgen\w*|iniziat\w*)",
            tr,
        )
        if m_sym is not None:
            site = (m_sym.group("s") or m_sym.group("s2") or "sintomo").lower()
            if "ginocch" in site:
                site_txt = "al ginocchio"
            elif "lomb" in site or site == "schiena":
                site_txt = "lombare"
            elif "spalla" in site:
                site_txt = "alla spalla"
            elif "anca" in site:
                site_txt = "all'anca"
            else:
                site_txt = "al distretto interessato"
            clauses.append(f"con insorgenza/peggioramento {site_txt} legato all'attività")
        else:
            clauses.append("con insorgenza/peggioramento legato all'attività")

    if re.search(
        r"(?i)(?:smess\w*|interrott\w*|sospes\w*|non\s+(?:ho\s+)?(?:fatto|vado)\s+pi[uù]).{0,60}"
        r"(?:palestra|allenament\w*|corsa|correr\w*)|"
        r"(?:palestra|allenament\w*|corsa).{0,80}(?:smess\w*|interrott\w*|sospes\w*)",
        tr,
    ):
        clauses.append(f"ha interrotto {act}")

    if re.search(
        r"(?i)(?:ultim\w*\s+giorn|negli\s+ultim|dopo\s+(?:aver\s+)?(?:smess|interrott|sospes)).{0,80}"
        r"(?:meglio|miglior)|"
        r"(?:palestra|allenament\w*|corsa).{0,100}(?:meglio|miglior).{0,60}"
        r"(?:smess|interrott|sospes|stop)",
        tr,
    ):
        clauses.append("con miglioramento dopo la sospensione dell'attività")

    if len(clauses) <= 1 and not symptom_linked:
        return ""

    out = clauses[0]
    for clause in clauses[1:]:
        # Sempre virgola: «; con insorgenza…» + strip ASR → mash telegrafico
        out += f", {clause.strip()}"
    if not out.endswith((".", "!", "?")):
        out += "."
    if out and out[0].islower():
        out = out[0].upper() + out[1:]
    return out


def _hpi_attivita_lavoro_da_grezzo(tr: str) -> str:
    """HPI evidence-gated: lavoro fisico come trigger (escluso ruolo attore/equitazione)."""
    if not _RX_ATTIVITA_LAVORO_FISICO.search(tr):
        return ""
    if re.search(r"(?i)\b(?:attore|provino|equitaz|cavallo)\b", tr):
        return ""

    clauses: List[str] = ["Riferisce sollecitazione da lavoro fisico"]

    if re.search(
        r"(?i)(?:lavor\w*|turno).{0,80}(?:peggior|dolore|fastid|male|insorgen)|"
        r"(?:dolore|fastid|male|peggior).{0,80}(?:durante|al\s+)lavor\w*|"
        r"lavor\w*.{0,60}(?:lomb|schiena|ginocch|spalla|cervical)",
        tr,
    ):
        m_site = re.search(
            r"(?i)(?:lomb\w*|schiena|ginocch\w*|spalla\w*|cervical\w*|collo)",
            tr,
        )
        site = m_site.group(0).lower() if m_site else ""
        if "lomb" in site or site == "schiena":
            site_txt = "lombare"
        elif "ginocch" in site:
            site_txt = "al ginocchio"
        elif "spalla" in site:
            site_txt = "alla spalla"
        elif "cervical" in site or site == "collo":
            site_txt = "cervicale"
        else:
            site_txt = "al distretto interessato"
        clauses.append(f"con peggioramento {site_txt} durante il turno/lavoro")

    if re.search(
        r"(?i)(?:ridott\w*|meno\s+ore|sospes\w*|cambiat\w*).{0,60}(?:lavor\w*|turno).{0,80}"
        r"(?:meglio|miglior)|"
        r"(?:lomb|schiena|ginocch).{0,80}(?:meglio|miglior).{0,60}lavor\w*",
        tr,
    ):
        clauses.append("con miglioramento dopo riduzione del carico lavorativo")

    if len(clauses) <= 1:
        return ""

    out = clauses[0]
    for clause in clauses[1:]:
        # Virgola (non «;»): evita mash telegrafico dopo strip ASR
        out += f", {clause.strip()}"
    if not out.endswith((".", "!", "?")):
        out += "."
    if out and out[0].islower():
        out = out[0].upper() + out[1:]
    return out


def hpi_attivita_sollecitazione_da_grezzo(transcript: str) -> str:
    """
    HPI trasversale attività/trigger: equitazione, sport, lavoro fisico.
    Solo fatti attestati — voce paziente, cronologia evidence-gated.
    """
    tr = _clean_transcript(transcript)
    if not tr:
        return ""
    for fn in (
        hpi_equitazione_attivita_da_grezzo,
        _hpi_attivita_sport_da_grezzo,
        _hpi_attivita_lavoro_da_grezzo,
    ):
        out = fn(tr)
        if out:
            return out
    return ""


def path_cura_lines(transcript: str) -> List[str]:
    """Bullet percorso cure (ortopedico, RM/TAC, infiltrazioni, fisio, osteopata)."""
    try:
        from core.soap_extract_quality import _path_cura_attestato_grezzo

        cues = list(_path_cura_attestato_grezzo(transcript) or [])
    except Exception:
        cues = []
    tr = _clean_transcript(transcript)
    if not tr:
        return []
    # TAC come imaging se non già coperto da RM
    if re.search(r"(?i)\btac\b", tr) and "TAC" not in cues and "RM" not in cues:
        cues.append("TAC")
    elif re.search(r"(?i)\btac\b", tr) and "TAC" not in cues:
        cues.append("TAC")
    # Episodio recente (~N giorni) se detto insieme a cure/trattamento (no luoghi hard-coded)
    ep = ""
    m_ep = re.search(
        r"(?i)(?:circa\s+)?(?P<n>\d+|dieci|quindici|venti)\s+giorn",
        tr,
    )
    if m_ep and re.search(
        r"(?i)(?:osteopat|trattament|manovr|infiltraz|fisioterap|ortoped)",
        tr,
    ):
        ep = f" (episodio recente ~{m_ep.group('n')} giorni)"
    if len(cues) < 1:
        return []
    line = "Percorso di cure già intrapreso: " + ", ".join(cues[:6]) + ep + "."
    return [line]


def linee_sintomi_inventario_da_grezzo(
    transcript: str,
    *,
    max_items: int = 22,
) -> Dict[str, List[str]]:
    """
    Inventario S evidence-gated.

    Ritorna ``{sintomi_attuali: [...], storia_recente: [...]}``.
    """
    tr = _clean_transcript(transcript)
    sint: List[str] = []
    storia: List[str] = []
    seen: Set[str] = set()
    if len(tr) < 60:
        return {"sintomi_attuali": [], "storia_recente": []}

    dom = inventario_domini_sintomatici(tr)

    # Activity/sport/work HPI is concomitant — NOT Motivo lead. Anatomical
    # HPI domains come first; activity appended after them (corpus-general).

    # --- Cervicale HPI ---
    if "cervicale" in dom:
        try:
            from core.soap_extract_quality import _frase_cervicale_da_grezzo

            fr = _frase_cervicale_da_grezzo(tr)
            pezzi_extra: List[str] = []
            onset_inc = onset_post_incidente_da_grezzo(tr)
            if onset_inc:
                pezzi_extra.append(onset_inc)
            elif re.search(
                r"(?i)(?:dopo|da\s+quando).{0,60}incident|"
                r"incident.{0,80}(?:cervical|collo|dolor)",
                tr,
            ):
                pezzi_extra.append("dopo incidente")
            if re.search(
                r"(?i)audio[\s\-]?vestibolar|esame\s+vestibolar|"
                r"mal\s+di\s+mare.{0,80}(?:settiman|giorn|collo|incident)|"
                r"(?:dopo|incident).{0,120}mal\s+di\s+mare",
                tr,
            ):
                pezzi_extra.append(
                    "esame audio-vestibolare / mal di mare post-incidente "
                    "(fase acuta ~2 settimane)"
                    if re.search(r"(?i)due\s+settiman", tr)
                    else "esame audio-vestibolare / mal di mare post-incidente"
                )
            if re.search(
                r"(?i)(?:cervical|collo|capo).{0,60}(?:notturn|alla\s+notte|di\s+notte)|"
                r"(?:notturn|alla\s+notte|di\s+notte).{0,60}(?:cervical|collo|capo|dolor\w*\s+al\s+collo)",
                tr,
            ):
                pezzi_extra.append("dolore notturno")
            if re.search(
                r"(?i)(?:moviment\w*|mobilit\w*).{0,40}(?:capo|collo|testa)|"
                r"(?:capo|collo|testa).{0,40}(?:limit|ridott)",
                tr,
            ):
                pezzi_extra.append("limitazione dei movimenti del capo")
            # Durata HPI solo se gated sul dominio (no follow-up / rehab altrui)
            dur = durata_hpi_per_dominio(tr, "cervicale")
            if dur and not onset_inc:
                pezzi_extra.append(dur)
            if fr:
                fr2 = re.sub(r"(?i)^riferisce\s+inoltre\s+", "", fr).strip()
                if fr2:
                    fr2 = fr2[0].upper() + fr2[1:]
                rich = _arricchisci_linea_hpi_anti_stub(
                    fr2 or fr, tr, "cervicale", extra_facts=pezzi_extra
                )
                rich = strip_durate_non_gate_da_voce(rich, "cervicale", tr)
                _add_line(sint, rich or fr2 or fr, seen=seen)
            else:
                if pezzi_extra:
                    head = _arricchisci_linea_hpi_anti_stub(
                        "Dolore/fastidio cervicale",
                        tr,
                        "cervicale",
                        extra_facts=pezzi_extra,
                    )
                    head = strip_durate_non_gate_da_voce(head, "cervicale", tr)
                    _add_line(sint, head, seen=seen)
                else:
                    snip = snippet_narrativa_paziente_da_grezzo(tr, "cervicale")
                    if snip:
                        _add_line(
                            sint,
                            strip_durate_non_gate_da_voce(snip, "cervicale", tr),
                            seen=seen,
                        )
            if re.search(r"(?i)(?:svegli|mattina).{0,60}(?:cervical|collo|dolor)", tr) or (
                re.search(r"(?i)dolor\w*.{0,40}(?:mattina|risvegli)", tr)
                and re.search(r"(?i)cervical|collo", tr)
            ):
                # Integra nel bullet cervicale (no seconda riga telegrafica ridondante)
                mattino = "intenso al risveglio / al mattino"
                if sint and not _hpi_fact_gia_coperto(sint[-1], mattino):
                    head = sint[-1].rstrip(".")
                    if re.search(r"(?i)cervical|collo|capo", head):
                        sint[-1] = head + ", " + mattino + "."
                    else:
                        _add_line(
                            sint,
                            "Dolore cervicale intenso al risveglio / al mattino",
                            seen=seen,
                        )
                elif not sint:
                    _add_line(
                        sint,
                        "Dolore cervicale intenso al risveglio / al mattino",
                        seen=seen,
                    )
        except Exception:
            pass

    # FANS/antinfiammatori senza recupero — HPI generale (qualsiasi dominio dominante)
    if _fans_senza_recupero_da_grezzo(tr):
        _add_line(
            storia,
            "Assunzione di antinfiammatori/FANS senza recupero utile della mobilità/sintomi",
            seen=seen,
        )

    # --- Dorso-lombare + estensione alleviante ---
    if "lombare" in dom:
        pezzi = ["Dolore dorso-lombare riferito"]
        if re.search(
            r"(?i)estension\w*.{0,80}(?:benefic|ridurre|allevi|meglio|fa\s+per)|"
            r"(?:benefic|allevi|meglio).{0,60}estension",
            tr,
        ):
            pezzi.append("migliora in estensione")
        dur_l = durata_hpi_per_dominio(tr, "lombare")
        if dur_l:
            pezzi.append(dur_l)
        if re.search(r"(?i)peggiora|da\s+seduta", tr) and re.search(
            r"(?i)lomb|schiena|dorso", tr
        ):
            # Solo se peggiora è vicino a lombare (finestra)
            if re.search(
                r"(?i)(?:lomb|schiena|dorso).{0,80}(?:peggiora|da\s+seduta)|"
                r"(?:peggiora|da\s+seduta).{0,80}(?:lomb|schiena|dorso)",
                tr,
            ):
                pezzi.append("peggiora da seduta / prolungata")
        rich_l = _arricchisci_linea_hpi_anti_stub(
            ", ".join(pezzi), tr, "lombare", extra_facts=[]
        )
        rich_l = strip_durate_non_gate_da_voce(rich_l, "lombare", tr)
        _add_line(sint, rich_l, seen=seen)

    # --- Spalla (con lateralità se attestata, anche via tendini/mano operata) ---
    if "spalla" in dom:
        try:
            from core.soap_extract_quality import _frase_spalla_da_grezzo

            fr = _frase_spalla_da_grezzo(tr)
            if fr:
                fr2 = re.sub(r"(?i)^riferisce\s+inoltre\s+", "", fr).strip()
                if fr2:
                    fr2 = fr2[0].upper() + fr2[1:]
                _add_line(sint, fr2 or fr, seen=seen)
        except Exception:
            lato = _lato_vicino(tr, r"(?i)\bspall\w*")
            if not lato:
                try:
                    from core.lateralita_chiarimenti_anamnesi import (
                        lateralita_spalla_chirurgica_da_grezzo,
                    )

                    lato = lateralita_spalla_chirurgica_da_grezzo(tr) or ""
                except Exception:
                    lato = ""
            lab = f"Fastidio/dolore alla spalla{(' ' + lato) if lato else ''}"
            _add_line(sint, lab, seen=seen)

    # --- Mandibolare / brux ---
    if "mandibolare" in dom:
        try:
            from core.soap_extract_quality import _frase_brux_da_grezzo

            fr = _frase_brux_da_grezzo(tr)
            if fr:
                fr2 = re.sub(r"(?i)^(?:riferisce|il\s+familiare\s+segnala)\s+", "", fr).strip()
                if fr2:
                    fr2 = fr2[0].upper() + fr2[1:]
                rich_b = _arricchisci_linea_hpi_anti_stub(
                    fr2 or fr, tr, "mandibolare", extra_facts=[]
                )
                _add_line(sint, rich_b or fr2 or fr, seen=seen)
        except Exception:
            # Solo se c'è evidenza brux vera nel grezzo (no false positive masticazione)
            if re.search(
                r"(?i)\b(?:bruxism\w*|serrament\w*|grignament\w*|digrign\w*)\b",
                tr,
            ):
                rich_b = _arricchisci_linea_hpi_anti_stub(
                    "Bruxismo / digrignamento notturno riferito",
                    tr,
                    "mandibolare",
                )
                _add_line(sint, rich_b, seen=seen)

    # --- Masticazione ---
    if "masticazione" in dom or "mandibolare" in dom:
        pezzi = ["Fastidio/difficoltà nella masticazione"]
        if re.search(r"(?i)cibi\s+duri|panino\s+duro|cibo\s+duro", tr):
            pezzi.append("di cibi duri")
        if re.search(r"(?i)impianti?", tr):
            pezzi.append("(impianti dentali riferiti)")
        if re.search(
            r"(?i)(?:tagli\s+(?:sulla|alla|della)\s+lingua|lingua\s+piena\s+di\s+tagli|"
            r"\bbite\b.{0,40}nott|bite\s+notturno|preso\s+il\s+bite)",
            tr,
        ):
            pezzi.append("tagli alla lingua; bite notturno")
        if re.search(
            r"(?i)(?:mandibol|mascell|\batm\b).{0,60}(?:dopo|da\s+quando|incident)|"
            r"(?:dopo|da\s+quando).{0,60}incident.{0,80}(?:mandibol|mascell|mastic)|"
            r"(?:dopo|da\s+quando).{0,40}incident.{0,120}mastico",
            tr,
        ):
            pezzi.append("dopo incidente")
        rich_m = _arricchisci_linea_hpi_anti_stub(
            " ".join(pezzi), tr, "masticazione", extra_facts=[]
        )
        _add_line(sint, rich_m, seen=seen)
    elif re.search(
        r"(?i)(?:tagli\s+(?:sulla|alla|della)\s+lingua|lingua\s+piena\s+di\s+tagli)"
        r".{0,80}\bbite\b|\bbite\b.{0,80}(?:tagli|lingua|nott)",
        tr,
    ):
        rich_m = _arricchisci_linea_hpi_anti_stub(
            "Tagli alla lingua con bite notturno riferito",
            tr,
            "masticazione",
        )
        _add_line(sint, rich_m, seen=seen)

    # --- Voce / lingua / impatto professionale vocale ---
    if "voce" in dom:
        pezzi_v = ["Fastidio/alterazione di voce o lingua"]
        if re.search(r"(?i)\bdoppiator", tr):
            pezzi_v.append("(professione vocale/doppiaggio)")
        if re.search(
            r"(?i)(?:dopo|da\s+quando).{0,80}incident|"
            r"incident.{0,100}(?:voce|lingua|parl)",
            tr,
        ):
            pezzi_v.append("dopo incidente")
        if re.search(
            r"(?i)(?:lavor\w*|profession).{0,100}(?:limit|imped|dopo|incident|fatic)|"
            r"(?:dopo|incident).{0,100}(?:lavor|profession)|"
            r"(?:al\s+lavoro|lavoro).{0,40}fatic",
            tr,
        ):
            pezzi_v.append("con impatto lavorativo")
        rich_v = _arricchisci_linea_hpi_anti_stub(
            " ".join(pezzi_v), tr, "voce", extra_facts=[]
        )
        _add_line(sint, rich_v, seen=seen)
    elif re.search(
        r"(?i)(?:incident|2024).{0,160}"
        r"(?:lavor\w*|profession|doppiator|non\s+(?:riesco|posso)\s+(?:pi[uù]\s+)?lavor)|"
        r"(?:lavor\w*|profession|doppiator).{0,120}"
        r"(?:dopo|da\s+quando|incident|limit|imped)",
        tr,
    ):
        rich_v = _arricchisci_linea_hpi_anti_stub(
            "Voce/lavoro: impatto lavorativo riferito dopo incidente/evento traumatico",
            tr,
            "voce",
        )
        _add_line(sint, rich_v, seen=seen)

    # --- Piede / capsulite MTP (non mashare in lombare) ---
    if "piede" in dom:
        pezzi_p: List[str] = []
        if re.search(r"(?i)capsulit", tr):
            lato_p = ""
            if re.search(
                r"(?i)(?:pied\w*|dito|capsulit\w*).{0,30}destr|"
                r"destr\w*.{0,30}(?:pied|dito|capsul|mtp)",
                tr,
            ):
                lato_p = " destro"
            elif re.search(
                r"(?i)(?:pied\w*|dito|capsulit\w*).{0,30}sinistr|"
                r"sinistr\w*.{0,30}(?:pied|dito|capsul|mtp)",
                tr,
            ):
                lato_p = " sinistro"
            pezzi_p.append(f"Capsulite del primo dito / MTP del piede{lato_p}")
        else:
            pezzi_p.append("Fastidio/dolore al piede")
            if re.search(r"(?i)alluce|primo\s+dito|mtp|metatarso", tr):
                pezzi_p.append("(primo raggio / alluce)")
        rich_p = _arricchisci_linea_hpi_anti_stub(
            " ".join(pezzi_p), tr, "piede", extra_facts=[]
        )
        _add_line(sint, rich_p, seen=seen)

    # --- Mano / parestesia notturna ---
    if "mano" in dom:
        lato = ""
        try:
            from core.lateralita_chiarimenti_anamnesi import (
                lateralita_parestesia_mano_da_grezzo,
            )

            lato = lateralita_parestesia_mano_da_grezzo(tr) or ""
        except Exception:
            lato = ""
        if not lato:
            # Fallback stretto: solo contesto addorment/parestesia (no therapy «Mano destra»)
            if re.search(
                r"(?i)a\s+sinistra.{0,60}addorment|sinistra.{0,40}addorment\w*\s+la\s+mano",
                tr,
            ):
                lato = "sinistra"
            elif re.search(
                r"(?i)a\s+destra.{0,60}addorment|destra.{0,40}addorment\w*\s+la\s+mano",
                tr,
            ):
                lato = "destra"
        body = "Parestesia/addormentamento della mano"
        if lato:
            body += f" {lato}"
        if re.search(r"(?i)notte|notturn|5\s+minut|riposo|letto|decubito", tr):
            body += " (anche notturno / a riposo)"
        if re.search(
            r"(?i)dopo\s+(?:il\s+)?trattament.{0,80}(?:meglio|miglior|risolt)|"
            r"(?:miglior|meglio).{0,60}(?:mano|addorment)",
            tr,
        ):
            body += ", con miglioramento dopo terapia"
        _add_line(sint, body, seen=seen)

    # --- Anca: passeggero/compenso ≠ motivo dominante; protesi resta APR ---
    if "anca" in dom or anca_passeggero_compenso_da_grezzo(tr):
        fr_pass = frase_anca_passeggero_da_grezzo(tr)
        if fr_pass:
            _add_line(sint, fr_pass, seen=seen)
        else:
            lato_op = _lato_vicino(tr, r"(?i)\banca\b|\bprotesi\b|\bcoxartros")
            if re.search(
                r"(?i)(?:destra\s+da\s+fare|controlater|anche\s+a\s+destra\s+da\s+fare)",
                tr,
            ):
                _add_line(
                    sint,
                    "Anca: protesi/coxartrosi riferite"
                    + (f" ({lato_op})" if lato_op else "")
                    + "; controlaterale ancora da trattare",
                    seen=seen,
                )
            if re.search(
                r"(?i)(?:guidare|macchina|auto).{0,100}(?:problem|anca|protesi)|"
                r"(?:problem|anca|protesi).{0,100}(?:guidare|macchina)",
                tr,
            ):
                _add_line(
                    sint,
                    "Limitazione ADL riferita (difficoltà legate all'anca/guida)",
                    seen=seen,
                )

    # --- Soft notes ginocchio/tallone solo se sintomo vero (non «non dà problemi») ---
    if "ginocchio" in dom:
        try:
            from core.soap_extract_quality import _frase_ginocchio_da_grezzo

            fr = _frase_ginocchio_da_grezzo(tr)
            if fr and not re.search(r"(?i)non\s+(?:mi\s+)?d[aà]\s+problem", fr):
                fr2 = re.sub(r"(?i)^riferisce\s+inoltre\s+", "", fr).strip()
                if fr2:
                    fr2 = fr2[0].upper() + fr2[1:]
                _add_line(sint, fr2 or fr, seen=seen)
        except Exception:
            pass

    # --- Attività / sollecitazione (concomitante — dopo distretti anatomici) ---
    act_hpi = hpi_attivita_sollecitazione_da_grezzo(tr)
    if act_hpi:
        _add_line(sint, act_hpi, seen=seen)

    # --- Concomitanti sistemici / anatomia+sintomo (formicolio, sonno, orecchio…) ---
    try:
        conc = inventario_concomitanti_da_grezzo(tr)
    except Exception:
        conc = {}
    for key in (
        "formicolio",
        "sonno_stanchezza",
        "orecchio",
        "vertigini",
        "addome",
        "coccige_fianco",
        "asfissia",
    ):
        fr = str(conc.get(key) or "").strip()
        if fr:
            _add_line(sint, fr, seen=seen)

    # --- Path of care → storia recente (not Motivo) ---
    for pl in path_cura_lines(tr):
        _add_line(storia, pl, seen=seen)

    return {
        "sintomi_attuali": sint[:max_items],
        "storia_recente": storia[: max(6, max_items // 2)],
    }


# Marker → offset prima menzione (cronologia = ordine di attestazione nel grezzo).
_OFFSET_MARKERS: Dict[str, str] = {
    "cervicale": r"(?i)\b(?:collo|cervical\w*)\b",
    "lombare": r"(?i)\b(?:lomb\w*|schiena|dorso[\s\-]?lomb)\b",
    "spalla": r"(?i)\bspall\w*\b",
    "ginocchio": r"(?i)\bginocch\w*\b",
    "masticazione": r"(?i)\b(?:mastic\w*|mandibol\w*|mascell\w*|\batm\b)\b",
    "mandibolare": r"(?i)\b(?:brux|digrign|grign|mandibol\w*|mascell\w*)\b",
    "voce": r"(?i)\b(?:voce|lingua|doppiator\w*|fonazion\w*)\b",
    "piede": r"(?i)\b(?:pied[ei]|alluce|capsulit\w*)\b",
    "mano": r"(?i)\b(?:man[oi]|parestes\w*|addorment\w*)\b",
    "anca": r"(?i)\b(?:anca|coxartros\w*)\b",
    "attivita": r"(?i)\b(?:equitaz|palestra|lavoro\s+fisico|sollecitaz)\b",
}


def offset_dominio_in_grezzo(transcript: str, dominio: str) -> Optional[int]:
    """Offset carattere della prima menzione attestata del dominio; None se assente."""
    tr = _clean_transcript(transcript)
    key = str(dominio or "").strip().lower()
    if key == "mandibolare":
        key = "masticazione" if "masticazione" in (inventario_domini_sintomatici(tr) or set()) else key
    rx = _OFFSET_MARKERS.get(key)
    if not rx or not tr:
        return None
    m = re.search(rx, tr)
    return int(m.start()) if m else None


def tempo_attestato_per_dominio(transcript: str, dominio: str) -> Optional[str]:
    """Espressione temporale evidence-gated (durata HPI o onset post-incidente)."""
    tr = _clean_transcript(transcript)
    key = str(dominio or "").strip().lower()
    if key in ("cervicale", "collo"):
        onset = onset_post_incidente_da_grezzo(tr)
        if onset:
            return onset
    dur = durata_hpi_per_dominio(tr, key)
    if dur:
        return dur
    return None


def fase_per_dominio(
    transcript: str,
    dominio: str,
    *,
    is_lead: bool = False,
) -> str:
    """
    Fase narrativa: onset | acuta | residua | concomitante.

    Euristica corpus-general su marker grezzo (non ordine anatomico fisso).
    """
    tr = _clean_transcript(transcript)
    key = str(dominio or "").strip().lower()
    blob_dom = key
    if key in ("cervicale", "collo") and re.search(
        r"(?i)(?:dopo|da\s+quando).{0,60}incident|incident.{0,80}(?:cervical|collo)",
        tr,
    ):
        return "onset"
    if key in ("cervicale", "collo") and re.search(
        r"(?i)mal\s+di\s+mare|audio[\s\-]?vestib|fase\s+acuta|due\s+settiman",
        tr,
    ):
        return "acuta"
    if key in ("cervicale", "collo") and re.search(
        r"(?i)ripresa|ho\s+ripreso|ripreso\s+per|attenuat|migliorat",
        tr,
    ):
        return "residua"
    if is_lead:
        return "attuale"
    if key in ("lombare", "ginocchio", "spalla", "piede", "masticazione", "mandibolare", "voce", "mano"):
        # Domini non-lead → concomitanti salvo onset dedicato
        if re.search(
            r"(?i)(?:dopo|da\s+quando).{0,40}" + re.escape(blob_dom[:6]),
            tr,
        ):
            return "onset"
        return "concomitante"
    return "concomitante"


def inventario_sintomi_strutturato_da_grezzo(
    transcript: str,
    *,
    max_items: int = 16,
) -> List[Dict[str, object]]:
    """
    Inventario S come lista di dict con cronologia.

    Campi: dominio, voce, offset_grezzo, fase, tempo_attestato.
    Compatibile con merge stringhe via ``voce``.
    """
    inv = linee_sintomi_inventario_da_grezzo(transcript, max_items=max_items)
    tr = _clean_transcript(transcript)
    lines = list(inv.get("sintomi_attuali") or [])
    if not lines:
        return []

    # Inferisci dominio da linea (marker)
    def _dom_from_line(line: str) -> str:
        low = line.lower()
        for key, rx in _OFFSET_MARKERS.items():
            if key == "attivita":
                continue
            if re.search(rx, low):
                return "masticazione" if key == "mandibolare" else key
        return ""

    rows: List[Dict[str, object]] = []
    lead_set = False
    for line in lines:
        dom = _dom_from_line(line)
        off = offset_dominio_in_grezzo(tr, dom) if dom else None
        tempo = tempo_attestato_per_dominio(tr, dom) if dom else None
        is_lead = not lead_set and bool(dom)
        if is_lead:
            lead_set = True
        fase = fase_per_dominio(tr, dom, is_lead=is_lead) if dom else "concomitante"
        rows.append(
            {
                "dominio": dom,
                "voce": line,
                "offset_grezzo": off,
                "fase": fase,
                "tempo_attestato": tempo,
            }
        )
    # Ordina per offset (menzione), None in coda
    rows.sort(
        key=lambda r: (
            10**9 if r.get("offset_grezzo") is None else int(r["offset_grezzo"]),  # type: ignore[arg-type]
            str(r.get("dominio") or ""),
        )
    )
    # Rivaluta lead = primo per offset
    if rows:
        for i, r in enumerate(rows):
            dom = str(r.get("dominio") or "")
            if not dom:
                continue
            r["fase"] = fase_per_dominio(tr, dom, is_lead=(i == 0))
            break
    return rows


def merge_inventario_in_estratto_inplace(
    estratto: Dict,
    transcript: str,
) -> Dict[str, int]:
    """
    Merge inventario grezzo in ``estratto_strutturato`` (anti-shrink).

    Non sostituisce linee ricche con stub; aggiunge solo fatti mancanti.
    """
    stats = {"sintomi_added": 0, "storia_added": 0}
    if not isinstance(estratto, dict):
        return stats
    inv = linee_sintomi_inventario_da_grezzo(transcript)
    if not inv["sintomi_attuali"] and not inv["storia_recente"]:
        return stats

    def _merge(key: str, extras: List[str], counter: str) -> None:
        cur = [
            str(x).strip()
            for x in (estratto.get(key) or [])
            if str(x).strip()
        ]
        blob = _norm_key(" ".join(cur))
        seen = {_norm_key(x) for x in cur}
        added = 0
        for g in extras:
            ng = _norm_key(g)
            if not ng or ng in seen:
                continue
            # Copertura per dominio: se già c'è cervicale ricco, non aggiungere stub
            if any(ng[:40] in k or k[:40] in ng for k in seen if k):
                continue
            # Marker dominio già presenti
            markers = (
                ("cervical", ("cervical", "collo", "capo")),
                ("mastic", ("mastic", "impiant", "mandibol", "mascell", "atm")),
                ("voce", ("voce", "lingua", "doppiator", "fonazion")),
                ("impatto lavorativ", ("impatto lavorativ", "lavor", "doppiator")),
                ("digrign", ("digrign", "brux", "serrament", "mascell")),
                ("brux", ("brux", "digrign", "serrament", "mascell")),
                ("addorment", ("addorment", "parestes", "mano")),
                ("percorso di cure", ("percorso di cure", "ortoped", "infiltraz")),
                ("dorso-lombare", ("dorso-lombare", "lombare", "lombalg")),
                ("spalla", ("spalla",)),
                ("equitaz", ("equitaz", "cavallo")),
            )
            skip = False
            for needle, toks in markers:
                if needle in ng and needle in (
                    "equitaz",
                    "palestra",
                    "lavoro fisico",
                    "attività sportiva",
                ) and not any(t in blob for t in toks):
                    skip = False
                    break
                if needle in ng and all(t in blob for t in toks[:1]):
                    # Se il grezzo-line è più ricco (path cues / durata), preferisci append
                    if needle == "percorso di cure" and "percorso di cure" not in blob:
                        skip = False
                    elif needle == "mastic" and "mastic" not in blob and "mandibol" not in blob:
                        skip = False
                    elif needle == "voce" and "voce" not in blob and "lingua" not in blob:
                        skip = False
                    elif needle == "impatto lavorativ" and "impatto lavorativ" not in blob:
                        skip = False
                    elif needle == "addorment" and "addorment" not in blob and "parestes" not in blob:
                        skip = False
                    elif needle in ("cervical", "dorso-lombare", "spalla") and any(
                        t in blob for t in toks
                    ):
                        # Dominio già coperto: aggiungi solo se porta slot HPI tipici mancanti
                        if needle == "cervical" and "notturn" in ng and "notturn" not in blob:
                            skip = False
                        elif needle == "dorso-lombare" and "estension" in ng and "estension" not in blob:
                            skip = False
                        else:
                            skip = True
                    break
            if skip:
                continue
            cur.append(g)
            seen.add(ng)
            blob = _norm_key(" ".join(cur))
            added += 1
        if added:
            estratto[key] = cur
            stats[counter] = added

    _merge("sintomi_attuali", inv["sintomi_attuali"], "sintomi_added")
    _merge("storia_recente_problema_attuale", inv["storia_recente"], "storia_added")
    return stats


def assicura_lateralita_righe_da_grezzo(
    lines: List[str],
    transcript: str,
    *,
    window: int = 140,
) -> List[str]:
    """Applica lateralità evidence-gated a ogni riga (APR/sintomi)."""
    tr = str(transcript or "").strip()
    if not tr:
        return list(lines or [])
    try:
        from core.lateralita_chiarimenti_anamnesi import (
            assicura_lateralita_anatomia_e_traumi_da_grezzo,
        )
    except Exception:
        return list(lines or [])
    out: List[str] = []
    for raw in lines or []:
        s = str(raw or "").strip()
        if not s:
            continue
        try:
            s2 = assicura_lateralita_anatomia_e_traumi_da_grezzo(s, tr, window=window)
            out.append(s2 or s)
        except Exception:
            out.append(s)
    return out
