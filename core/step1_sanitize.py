# -*- coding: utf-8 -*-
"""Step 1 — rilevamento e bonifica delle degenerazioni dell'LLM.

Gli LLM possono entrare in *loop di ripetizione* (la stessa frase emessa decine o
centinaia di volte fino al limite di token). È un guasto generico e ad alta
firma: una frase clinica reale non si ripete identica decine di volte.

Questo modulo offre:
  - `repetition_stats`: misura il grado di ripetizione (per il gate);
  - `collapse_repetitions`: collassa le ripetizioni mantenendo la prima occorrenza
    (bonifica difensiva di una narrativa già prodotta).

Domain-agnostic: nessun termine clinico cablato, funziona su qualsiasi colloquio.
"""

from __future__ import annotations

import re
from typing import Dict, List

# Spezza in "frasi" su confine di punteggiatura o newline, conservando testo utile.
_SENT_SPLIT = re.compile(r"(?<=[.!?;:])\s+|\n+")
_FRAG_SPLIT = re.compile(r"(?<=[.!?;:,])\s+|\n+")


def _norm_sentence(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def _sentences(text: str) -> List[str]:
    return [p for p in _SENT_SPLIT.split(text or "") if p and p.strip()]


def _fragments(text: str) -> List[str]:
    out: List[str] = []
    for p in _FRAG_SPLIT.split(text or ""):
        if not p or not p.strip():
            continue
        n = _norm_sentence(p)
        if "nessun dato clinico esplicito" in n:
            continue
        out.append(p)
    return out


def repetition_stats(text: str, *, min_len: int = 12) -> Dict[str, float]:
    """
    Statistiche di ripetizione sulle frasi (>= min_len caratteri).

    Ritorna:
      - sentences: n. frasi considerate;
      - unique: n. frasi distinte;
      - duplicate_ratio: quota di frasi che sono ripetizioni (0..1);
      - max_repeat: massimo n. di occorrenze di una stessa frase.
    """
    counts: Dict[str, int] = {}
    considered = 0
    for s in _sentences(text):
        n = _norm_sentence(s)
        if len(n) < min_len:
            continue
        considered += 1
        counts[n] = counts.get(n, 0) + 1
    if considered == 0:
        return {"sentences": 0, "unique": 0, "duplicate_ratio": 0.0, "max_repeat": 0}
    unique = len(counts)
    max_repeat = max(counts.values())
    duplicate_ratio = 1.0 - (unique / considered)
    return {
        "sentences": considered,
        "unique": unique,
        "duplicate_ratio": round(duplicate_ratio, 4),
        "max_repeat": max_repeat,
    }


def fragment_repetition_stats(text: str, *, min_len: int = 8) -> Dict[str, float]:
    counts: Dict[str, int] = {}
    considered = 0
    for s in _fragments(text):
        n = _norm_sentence(s)
        if len(n) < min_len:
            continue
        considered += 1
        counts[n] = counts.get(n, 0) + 1
    if considered == 0:
        return {"fragments": 0, "unique": 0, "duplicate_ratio": 0.0, "max_repeat": 0}
    unique = len(counts)
    max_repeat = max(counts.values())
    duplicate_ratio = 1.0 - (unique / considered)
    return {
        "fragments": considered,
        "unique": unique,
        "duplicate_ratio": round(duplicate_ratio, 4),
        "max_repeat": max_repeat,
    }


def ngram_repetition_stats(text: str, *, n: int = 4, min_ngrams: int = 40) -> Dict[str, float]:
    tokens = re.findall(r"\w+", (text or "").lower())
    if len(tokens) < n:
        return {"ngrams": 0, "unique": 0, "repeat_ratio": 0.0, "max_repeat": 0}
    counts: Dict[str, int] = {}
    total = 0
    for i in range(len(tokens) - n + 1):
        ng = " ".join(tokens[i : i + n])
        total += 1
        counts[ng] = counts.get(ng, 0) + 1
    if total < min_ngrams:
        return {"ngrams": 0, "unique": 0, "repeat_ratio": 0.0, "max_repeat": 0}
    unique = len(counts)
    max_repeat = max(counts.values()) if counts else 0
    repeat_ratio = (total - unique) / total if total else 0.0
    return {
        "ngrams": total,
        "unique": unique,
        "repeat_ratio": round(repeat_ratio, 4),
        "max_repeat": max_repeat,
    }


def is_degenerate(
    text: str,
    *,
    max_repeat_abs: int = 4,
    duplicate_ratio_max: float = 0.35,
    frag_max_repeat_abs: int = 6,
    frag_min_fragments: int = 12,
    ngram_max_repeat_abs: int = 8,
    ngram_repeat_ratio_max: float = 0.30,
) -> bool:
    """
    Vero se il testo mostra una degenerazione da loop: una frase ripetuta troppe
    volte in assoluto, oppure una quota di duplicati troppo alta su volume non
    banale. Soglie pensate per alta precisione (pochissimi falsi positivi).
    """
    st = repetition_stats(text)
    sentence_signal = False
    if st["sentences"] >= 6:
        sentence_signal = (st["max_repeat"] >= max_repeat_abs) or (
            st["duplicate_ratio"] >= duplicate_ratio_max
        )
    if sentence_signal:
        return True
    frag_stats = fragment_repetition_stats(text)
    if frag_stats["fragments"] >= frag_min_fragments and frag_stats["max_repeat"] >= frag_max_repeat_abs:
        return True
    ng = ngram_repetition_stats(text)
    if ng["max_repeat"] >= ngram_max_repeat_abs:
        return True
    if ng["ngrams"] >= 40 and ng["repeat_ratio"] >= ngram_repeat_ratio_max:
        return True
    return False


_RX_BRACE_ONLY_LINE = re.compile(r'(?m)^[\s{}\[\],"]+$')
_RX_TRAILING_BRACE = re.compile(r':[ \t]*[{}\[\]]+[ \t]*$', re.M)
_RX_INLINE_BRACE = re.compile(r'(?<!\w)[{}](?!\w)')


def strip_json_artifacts(text: str) -> str:
    """Rimuove residui JSON che trapelano dall'output LLM (graffe nude, righe `{`, `: {`)."""
    if not text:
        return ""
    t = _RX_BRACE_ONLY_LINE.sub("", text)
    t = _RX_TRAILING_BRACE.sub(":", t)
    t = _RX_INLINE_BRACE.sub("", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


# --- Bonifica degli "scaffolding" che l'LLM riversa nella prosa ---------------
#
# Oltre ai loop di ripetizione, un guasto generico è l'LLM che incolla nel campo
# di testo libero pezzi della propria *struttura*: nomi dei campi dello schema,
# oggetti pseudo-JSON, header markdown. Sono firme non cliniche e ad alta
# precisione: si possono rimuovere senza toccare gli output sani.

# Identificatori dello SCHEMA Step 1 (NON termini clinici): non devono mai
# comparire come etichette dentro la prosa. Se l'LLM li "ecoa", è scaffolding.
_SCHEMA_FIELD_KEYS = (
    "narrativa_clinica_estratta",
    "anamnesi_blocco",
    "sintomi_riferiti_blocco",
    "palpatoria_blocco",
    "valutazione_funzionale_blocco",
    "assessment_blocco",
    "plan_blocco",
)

# Eco di un nome-campo schema: dal nome-campo fino alla riga vuota / sezione / fine.
_RX_SCHEMA_ECHO = re.compile(
    r"(?is)\b(?:" + "|".join(_SCHEMA_FIELD_KEYS) + r")\s*\.?\s*:.*?"
    r"(?=\n\s*\n|\nANAMNESI|\nOBIETTIVO|\nVALUTAZIONE|\nPLAN|$)"
)

# Chiavi i cui valori sono METADATI (scartati); gli altri valori (testo clinico) si tengono.
# Coprono lo schema dei "problemi" e quello dei "facts" (FactEvidence/ClinicalFact).
_META_KEYS = {
    # problemi/assessment
    "problema_n", "problema", "n", "tipo", "gravita", "gravità",
    "stato_evolutivo", "stato", "priorita", "priorità", "id",
    # facts
    "fact_id", "fonte", "temporalita", "temporalità", "sezione_soap_probabile",
    "evidenza_testuale", "confidenza", "distretto", "lateralita", "lateralità",
    "clinicamente_rilevante", "categoria",
}

_RX_BRACE_OBJ = re.compile(r"\{([^{}]*)\}")
_RX_KV_PAIR = re.compile(r"^([\w ]+?)\s*\.?\s*:\s*(.*)$", re.S)

# Marcatore ad ALTA PRECISIONE di una chiave serializzata trapelata: "Parola.:".
# La prosa clinica reale usa "Parola:" (es. "Sintomi riferiti:"), MAI "Parola.:".
# Il punto prima dei due punti è l'artefatto della serializzazione chiave→testo.
_RX_FIELD_KEY = re.compile(r"([A-Za-z_][\w]*)\s*\.\s*:\s*")

# Confine di sezione: oltre questo il dump è finito e il testo va SEMPRE conservato
# (evita che una chiave-metadato in coda "ingoi" la sezione successiva).
_RX_SECTION_BOUNDARY = re.compile(
    r"\n(?=\s*(?:Sintomi riferiti|Palpazione|Valutazione funzionale|OBIETTIVO|"
    r"VALUTAZIONE|PLAN|ANAMNESI|Anamnesi)\b)|\n\s*\n"
)
_RX_MD_HEADER = re.compile(r"#{1,6}[ \t]*")
_RX_LITERAL_ESC = re.compile(r"\\+[ntr]")
# Etichetta di sotto-sezione rimasta SENZA contenuto (seguita da riga vuota / fine):
# tipicamente il residuo dopo aver rimosso un'eco. NON tocca le etichette il cui
# contenuto sta sulla riga successiva (formato canonico, es. "PLAN:\nProgrammare...").
_RX_EMPTY_LABEL = re.compile(
    r"(?im)^[ \t]*(?:sintomi riferiti|palpazione tart|valutazione funzionale|"
    r"anamnesi|plan|assessment)[ \t]*:[ \t]*(?:\n[ \t]*(?=\n|\Z)|\Z)"
)


def _flatten_brace_object(inner: str) -> str:
    """`{Problema_n.: 1, Descrizione.: X., Tipo.: Y.}` → prosa coi soli valori clinici."""
    vals: List[str] = []
    for piece in inner.split(","):
        piece = piece.strip()
        if not piece:
            continue
        m = _RX_KV_PAIR.match(piece)
        if not m:
            vals.append(piece)
            continue
        key = m.group(1).strip().lower().rstrip(".")
        val = m.group(2).strip().strip('"')
        if not val or key in _META_KEYS:
            continue
        if re.fullmatch(r"[\d.\s]+", val):  # valore puramente numerico → metadato
            continue
        vals.append(val)
    return " ".join(v for v in vals if v).strip()


def _flatten_brace_objects(text: str) -> str:
    return _RX_BRACE_OBJ.sub(lambda m: _flatten_brace_object(m.group(1)), text)


def _strip_field_dumps(text: str) -> str:
    """
    Bonifica i dump di record serializzati riversati *inline* nella prosa (senza
    graffe), del tipo: "Fact_id.: F0001. Testo.: <clinica>. Tipo.: ... Confidenza.: ...".

    Usa il marcatore `Parola.:` (alta precisione) come confine: tiene i valori delle
    chiavi-contenuto/sconosciute, scarta quelli delle chiavi-metadato. Conserva il
    testo prima del primo marcatore (prefisso di sezione, es. "Anamnesi: ...").
    """
    markers = list(_RX_FIELD_KEY.finditer(text))
    if len(markers) < 2:
        return text  # nessun dump (al più un'etichetta isolata, lasciata com'è)
    out = [text[: markers[0].start()]]
    for i, m in enumerate(markers):
        key = m.group(1).strip().lower().rstrip(".")
        seg_end = markers[i + 1].start() if i + 1 < len(markers) else len(text)
        segment = text[m.end() : seg_end]
        # Se nel segmento ricomincia una sezione, il dump finisce lì: lo spill si conserva.
        bnd = _RX_SECTION_BOUNDARY.search(segment)
        val, spill = (segment[: bnd.start()], segment[bnd.start() :]) if bnd else (segment, "")
        if key not in _META_KEYS:
            out.append(val)  # contenuto/sconosciuta → tieni il valore (senza etichetta)
        out.append(spill)    # testo oltre il confine di sezione → sempre conservato
    cleaned = "".join(out)
    cleaned = re.sub(r'["“”]', "", cleaned)                 # virgolette orfane dai valori
    cleaned = re.sub(r"\s*,\s*-\s*", " ", cleaned)          # separatori ", -" tra record
    cleaned = re.sub(r"\s*,\s*(?=[A-ZÀ-Ý])", ". ", cleaned)  # virgola prima di nuova frase
    cleaned = re.sub(r"\.\s*\.", ".", cleaned)               # punti doppi
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    return cleaned


def has_structured_leak(text: str) -> bool:
    """Vero se il testo contiene scaffolding JSON/markdown trapelato (graffe, nomi-campo, `###`)."""
    s = text or ""
    if not s:
        return False
    if "{" in s or "}" in s:
        return True
    low = s.lower()
    if any(k in low for k in _SCHEMA_FIELD_KEYS):
        return True
    if _RX_MD_HEADER.search(s) or _RX_LITERAL_ESC.search(s):
        return True
    if len(_RX_FIELD_KEY.findall(s)) >= 2:  # dump di campi serializzati ("Parola.: ...")
        return True
    return False


def strip_structured_leaks(text: str) -> str:
    """
    Rimuove in modo conservativo lo scaffolding non clinico che l'LLM riversa
    nella narrativa: eco dei nomi-campo schema, oggetti pseudo-JSON (di cui
    conserva i soli valori clinici), header markdown, escape letterali `\\n`.
    """
    if not text:
        return ""
    t = _RX_SCHEMA_ECHO.sub("", text)      # 1. eco "Narrativa_clinica_estratta.: ..."
    t = _flatten_brace_objects(t)          # 2. {Problema_n.: 1, Descrizione.: X} → "X"
    t = _strip_field_dumps(t)              # 2b. dump inline "Fact_id.: ... Testo.: X ..." → "X"
    t = _RX_MD_HEADER.sub("", t)           # 3. ### header
    t = _RX_LITERAL_ESC.sub(" ", t)        # 4. \n \t \r letterali
    t = strip_json_artifacts(t)            # 5. graffe nude residue
    t = _RX_EMPTY_LABEL.sub("", t)         # 6. etichette rimaste senza contenuto
    t = re.sub(r"\.\s*,", ".", t)          # 7. ".," → "." (separatori orfani)
    t = re.sub(r"([A-ZÀ-Ý][\w]{1,28}:)\s+\1", r"\1", t)  # 8. "Anamnesi: Anamnesi:" → "Anamnesi:"
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"[ \t]+\n", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def sanitize_step1_narrativa(text: str) -> tuple[str, bool]:
    """
    Bonifica difensiva e **condizionata** della narrativa Step 1.

    Regola generale, domain-agnostic:
      - se il testo è degenerato (loop di ripetizione) → collassa le ripetizioni
        e rimuove lo scaffolding;
      - altrimenti, se contiene scaffolding trapelato (graffe, nomi-campo schema,
        `###`, escape letterali) → lo rimuove (nessun collasso);
      - altrimenti lo lascia **identico** (no-op), per non toccare gli output sani.

    Ritorna (testo_bonificato, modificato).
    """
    s = text or ""
    if not s.strip():
        return "", False
    work = s
    # 1) Prima lo scaffolding (graffe ancora intatte): il flatten ha bisogno dei `{...}`.
    if has_structured_leak(work):
        work = strip_structured_leaks(work)
    # 2) Poi, se persiste un loop di ripetizione, collassa e ripulisci di nuovo.
    if is_degenerate(work):
        work = strip_structured_leaks(collapse_repetitions(work))
    return work, (work != s)


def collapse_repetitions(text: str, *, keep: int = 1, min_len: int = 12) -> str:
    """
    Collassa le ripetizioni: mantiene al più `keep` occorrenze per frase distinta
    (default 1), preservando l'ordine e i ritorni a capo significativi. Le frasi
    corte (< min_len) non vengono deduplicate (titoli, separatori, "OK", ecc.).
    """
    if not (text or "").strip():
        return ""
    seen: Dict[str, int] = {}
    out_parts: List[str] = []
    # Tokenizziamo conservando i separatori (newline e spazi dopo punteggiatura).
    tokens = re.split(r"(\n+|(?<=[.!?;:])\s+)", text)
    for tok in tokens:
        if tok is None or tok == "":
            continue
        if re.fullmatch(r"\n+|\s+", tok):
            out_parts.append(tok)
            continue
        n = _norm_sentence(tok)
        if len(n) < min_len:
            out_parts.append(tok)
            continue
        c = seen.get(n, 0)
        if c < keep:
            seen[n] = c + 1
            out_parts.append(tok)
        # else: ripetizione → scartata
    cleaned = "".join(out_parts)
    # Normalizza spazi/righe in eccesso lasciati dalle rimozioni.
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned = re.sub(r"(?:[ \t]*\n){3,}", "\n\n", cleaned)
    return cleaned.strip()
