# -*- coding: utf-8 -*-
"""
Acquisizione seduta: modo + segmenti microfono / clinico (fondazione).

Due modi (campo ``acquisizione_modo``; UI Smart senza select — default ``colloquio``):
- ``colloquio`` — dialogo paziente/terapista registrato
- ``solo_terapista`` — referto dettato solo dal terapista (no audio paziente); impostabile via API

Due vie equivalenti per testo clinico (reinterpretazione O-A-P), entrambe → ``source=clinico``:
1. Campo note («Note / reinterpretazione clinico») → ``note_operatore`` / ``note_cliniche``
2. Inline nel box unico: ``⟦mic:clinico_o⟧…⟦/mic⟧`` (mic-on) e/o ``⟦clinico⟧…⟦/clinico⟧``

Vedi ``docs/ACQUISIZIONE_VOCE.md`` per il contratto.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

MODO_COLLOQUIO = "colloquio"
MODO_SOLO_TERAPISTA = "solo_terapista"
MODI_VALIDI = frozenset({MODO_COLLOQUIO, MODO_SOLO_TERAPISTA})

SOURCE_CLINICO_O = "clinico_o"
SOURCE_CLINICO = "clinico"

SEGMENT_OPEN = f"⟦mic:{SOURCE_CLINICO_O}⟧"
SEGMENT_CLOSE = "⟦/mic⟧"
CLINICO_OPEN = "⟦clinico⟧"
CLINICO_CLOSE = "⟦/clinico⟧"

# Contratto comandi vocali (IT) — toggle cattura senza cambiare box.
VOICE_CMD_REGISTRA = ("registra", "riprendi", "continua registrazione")
VOICE_CMD_PAUSA = ("pausa", "stop registrazione", "ferma registrazione", "pausa registrazione")

# Spazi opzionali dopo «mic:» / intorno al tag: ASR/UI a volte emette «⟦mic: clinico_o⟧».
_RX_SEGMENT = re.compile(
    r"⟦mic:\s*(?P<source>[a-z0-9_]+)\s*⟧(?P<body>.*?)⟦\s*/\s*mic\s*⟧",
    flags=re.DOTALL | re.IGNORECASE,
)
_RX_CLINICO_BLOCK = re.compile(
    r"⟦\s*clinico\s*⟧(?P<body>.*?)⟦\s*/\s*clinico\s*⟧",
    flags=re.DOTALL | re.IGNORECASE,
)
# Qualsiasi blocco clinico (mic-* o ⟦clinico⟧) — per strip dialogo paziente
_RX_ANY_CLINICO = re.compile(
    r"(?:⟦mic:\s*(?P<source>[a-z0-9_]+)\s*⟧(?P<body_mic>.*?)⟦\s*/\s*mic\s*⟧|"
    r"⟦\s*clinico\s*⟧(?P<body_cli>.*?)⟦\s*/\s*clinico\s*⟧)",
    flags=re.DOTALL | re.IGNORECASE,
)


def normalize_modo(value: Any) -> str:
    raw = str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "colloquio": MODO_COLLOQUIO,
        "dialogo": MODO_COLLOQUIO,
        "paziente": MODO_COLLOQUIO,
        "a": MODO_COLLOQUIO,
        "solo_terapista": MODO_SOLO_TERAPISTA,
        "soloterapista": MODO_SOLO_TERAPISTA,
        "terapista": MODO_SOLO_TERAPISTA,
        "referto": MODO_SOLO_TERAPISTA,
        "b": MODO_SOLO_TERAPISTA,
    }
    return aliases.get(raw, MODO_COLLOQUIO if raw not in MODI_VALIDI else raw)


def canonicalize_segment_markers(text: str) -> str:
    """
    Normalizza tag mic/clinico con spazi accidentali (es. post-punteggiatura UI):
    ``⟦mic: clinico_o⟧`` → ``⟦mic:clinico_o⟧``, ``⟦ / mic ⟧`` → ``⟦/mic⟧``.
    """
    t = str(text or "")
    if "⟦" not in t:
        return t
    t = re.sub(
        r"⟦\s*mic\s*:\s*([a-z0-9_]+)\s*⟧",
        lambda m: f"⟦mic:{m.group(1).lower()}⟧",
        t,
        flags=re.IGNORECASE,
    )
    t = re.sub(r"⟦\s*/\s*mic\s*⟧", SEGMENT_CLOSE, t, flags=re.IGNORECASE)
    t = re.sub(r"⟦\s*clinico\s*⟧", CLINICO_OPEN, t, flags=re.IGNORECASE)
    t = re.sub(r"⟦\s*/\s*clinico\s*⟧", CLINICO_CLOSE, t, flags=re.IGNORECASE)
    return t


def wrap_mic_segment(text: str, *, source_segment: str = SOURCE_CLINICO_O) -> str:
    """Avvolge testo catturato a microfono acceso."""
    body = str(text or "").strip()
    if not body:
        return ""
    src = str(source_segment or SOURCE_CLINICO_O).strip() or SOURCE_CLINICO_O
    return f"⟦mic:{src}⟧{body}⟦/mic⟧"


def wrap_clinico_segment(text: str) -> str:
    """Avvolge reinterpretazione clinico inline (marcatori ``⟦clinico⟧``)."""
    body = str(text or "").strip()
    if not body:
        return ""
    return f"{CLINICO_OPEN}{body}{CLINICO_CLOSE}"


def append_mic_segment(
    existing: str,
    new_text: str,
    *,
    source_segment: str = SOURCE_CLINICO_O,
) -> str:
    """Appende un segmento mic al grezzo (con marcatore)."""
    wrapped = wrap_mic_segment(new_text, source_segment=source_segment)
    if not wrapped:
        return str(existing or "")
    cur = str(existing or "").rstrip()
    if not cur:
        return wrapped
    return cur + "\n" + wrapped


def append_clinico_segment(existing: str, new_text: str) -> str:
    """Appende un blocco ``⟦clinico⟧`` al grezzo."""
    wrapped = wrap_clinico_segment(new_text)
    if not wrapped:
        return str(existing or "")
    cur = str(existing or "").rstrip()
    if not cur:
        return wrapped
    return cur + "\n" + wrapped


def parse_segment_spans(grezzo: str) -> List[Dict[str, Any]]:
    """
    Estrae span mic dal grezzo.

    Ogni item: ``source_segment``, ``text``, ``start``, ``end`` (offset nel grezzo).
    """
    tr = str(grezzo or "")
    out: List[Dict[str, Any]] = []
    for m in _RX_SEGMENT.finditer(tr):
        src = str(m.group("source") or "").strip().lower() or SOURCE_CLINICO_O
        body = str(m.group("body") or "")
        out.append(
            {
                "source_segment": src,
                "text": body.strip(),
                "start": m.start(),
                "end": m.end(),
                "body_start": m.start("body"),
                "body_end": m.end("body"),
                "provenance": "mic_on",
            }
        )
    return out


def parse_clinico_block_spans(grezzo: str) -> List[Dict[str, Any]]:
    """Estrae span ``⟦clinico⟧…⟦/clinico⟧`` (reinterpretazione inline)."""
    tr = str(grezzo or "")
    out: List[Dict[str, Any]] = []
    for m in _RX_CLINICO_BLOCK.finditer(tr):
        body = str(m.group("body") or "")
        out.append(
            {
                "source_segment": SOURCE_CLINICO,
                "text": body.strip(),
                "start": m.start(),
                "end": m.end(),
                "body_start": m.start("body"),
                "body_end": m.end("body"),
                "provenance": "inline_clinico",
            }
        )
    return out


def collect_clinico_bodies(
    grezzo: str,
    *,
    note_cliniche: str = "",
) -> List[Dict[str, Any]]:
    """
    Corpi clinico da grezzo (mic + ⟦clinico⟧) e/o campo note.

    Ogni item: ``text``, ``source_segment``, ``provenance``, offset opzionali.
    """
    out: List[Dict[str, Any]] = []
    for span in parse_segment_spans(grezzo):
        src = str(span.get("source_segment") or "").lower()
        if src not in (SOURCE_CLINICO_O, SOURCE_CLINICO, "clinico_o", "clinico"):
            # mic con altre etichette: trattale comunque come clinico se mic-*
            if not src.startswith("clinico"):
                continue
        text = str(span.get("text") or "").strip()
        if len(text) < 3:
            continue
        out.append(span)
    for span in parse_clinico_block_spans(grezzo):
        text = str(span.get("text") or "").strip()
        if len(text) < 3:
            continue
        out.append(span)
    note = str(note_cliniche or "").strip()
    if len(note) >= 3:
        out.append(
            {
                "source_segment": SOURCE_CLINICO,
                "text": note,
                "start": None,
                "end": None,
                "body_start": None,
                "body_end": None,
                "provenance": "notes",
            }
        )
    return out


# Footer composto da ``compose_testo_per_analisi`` (Smart/Clinica → Gemini).
_MARKER_NOTE_OPERATORE = "NOTE AGGIUNTIVE DELL'OPERATORE"
_SEP_NOTE_OPERATORE = (
    "═══════════════════════════════════════════════════════════════════════════════════"
)


def split_analisi_grezzo_e_note(testo: str) -> Tuple[str, str]:
    """
    Separa colloquio e blocco note dal payload analisi composto.

    Ritorna ``(dialogo_o_grezzo, note_cliniche)``.
    Se non c'è footer note, note = \"\" e dialogo = testo intero.
    """
    tr = str(testo or "")
    if not tr.strip():
        return "", ""
    tl = tr.lower()
    ml = _MARKER_NOTE_OPERATORE.lower()
    last = -1
    pos = 0
    while True:
        i = tl.find(ml, pos)
        if i < 0:
            break
        last = i
        pos = i + 1
    if last < 0:
        return tr.strip(), ""
    before = tr[:last]
    idx_sep = before.rfind(_SEP_NOTE_OPERATORE)
    cut = idx_sep if idx_sep >= 0 else last
    dialogo = tr[:cut].rstrip()
    # Corpo note: dopo la riga marker (salta eventuale ":" e sep finali)
    tail = tr[last:]
    # Rimuovi intestazione marker + sep decorativi
    lines = tail.splitlines()
    body_lines: List[str] = []
    seen_marker = False
    for ln in lines:
        if not seen_marker:
            if _MARKER_NOTE_OPERATORE.lower() in ln.lower():
                seen_marker = True
            continue
        if _SEP_NOTE_OPERATORE in ln:
            continue
        # Intestazione etichetta CLINICO (non corpo clinico)
        if re.match(r"(?i)^\s*CLINICO\b", ln) or "【CLINICO" in ln:
            continue
        body_lines.append(ln)
    note = "\n".join(body_lines).strip()
    return dialogo, note


def patient_dialogue_text(grezzo: str) -> str:
    """
    Dialogo paziente / unmarked: rimuove segmenti clinico (mic + ⟦clinico⟧)
    e il footer ``NOTE AGGIUNTIVE DELL'OPERATORE`` se presente.

    Usato per estrazione S (voce paziente), senza reinterpretazione terapista.
    """
    tr = str(grezzo or "")
    if not tr:
        return ""
    dialogo, _notes = split_analisi_grezzo_e_note(tr)
    cleaned = _RX_ANY_CLINICO.sub(" ", dialogo or tr)
    return re.sub(r"[ \t]{2,}", " ", cleaned).strip()


def strip_segment_markers(grezzo: str) -> str:
    """Rimuove solo i marcatori mic/clinico, lascia il testo interno."""
    tr = str(grezzo or "")
    if not tr:
        return ""
    out = _RX_SEGMENT.sub(lambda m: str(m.group("body") or ""), tr)
    out = _RX_CLINICO_BLOCK.sub(lambda m: str(m.group("body") or ""), out)
    return out


def match_voice_command(utterance: str) -> Optional[str]:
    """
    Riconosce comando vocale su frase breve.

    Ritorna ``'registra'`` | ``'pausa'`` | None.
    """
    t = re.sub(r"\s+", " ", str(utterance or "").strip().lower())
    if not t or len(t) > 48:
        return None
    # Solo comando (eventuale punteggiatura), non frase clinica lunga
    t_clean = re.sub(r"[.!?…,;:]+$", "", t).strip()
    for cmd in VOICE_CMD_REGISTRA:
        if t_clean == cmd or t_clean.startswith(cmd + " "):
            return "registra"
    for cmd in VOICE_CMD_PAUSA:
        if t_clean == cmd or t_clean.startswith(cmd + " "):
            return "pausa"
    # Alias corti
    if t_clean in ("stop", "ferma", "pausa"):
        return "pausa"
    if t_clean in ("registra", "riprendi"):
        return "registra"
    return None


def segmenti_to_json(segmenti: List[Dict[str, Any]]) -> str:
    try:
        return json.dumps(list(segmenti or []), ensure_ascii=False)
    except Exception:
        return "[]"


def segmenti_from_json(raw: Any) -> List[Dict[str, Any]]:
    if isinstance(raw, list):
        return [x for x in raw if isinstance(x, dict)]
    s = str(raw or "").strip()
    if not s:
        return []
    try:
        data = json.loads(s)
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    return [x for x in data if isinstance(x, dict)]


def merge_segment_meta(
    existing_json: Any,
    *,
    start: int,
    end: int,
    source_segment: str = SOURCE_CLINICO_O,
    text: str = "",
) -> str:
    """Aggiunge uno span alla meta JSON (offset sul grezzo)."""
    lst = segmenti_from_json(existing_json)
    lst.append(
        {
            "source_segment": str(source_segment or SOURCE_CLINICO_O),
            "start": int(start),
            "end": int(end),
            "text": str(text or "")[:500],
        }
    )
    return segmenti_to_json(lst)


def acquisizione_meta_from_colloquio(colloquio: Any) -> Dict[str, Any]:
    """Legge modo + segmenti da riga colloquio / dict."""
    if not isinstance(colloquio, dict):
        return {"modo": MODO_COLLOQUIO, "segmenti": []}
    modo = normalize_modo(colloquio.get("acquisizione_modo"))
    segs = segmenti_from_json(colloquio.get("acquisizione_segmenti_json"))
    if not segs:
        grezzo = str(
            colloquio.get("testo_colloquio_grezzo")
            or colloquio.get("testo_colloquio")
            or ""
        )
        segs = [
            {
                "source_segment": s["source_segment"],
                "start": s["start"],
                "end": s["end"],
                "text": s["text"][:500],
            }
            for s in parse_segment_spans(grezzo)
        ]
    return {"modo": modo, "segmenti": segs}


def build_segment_record_from_append(
    before: str, appended_wrapped: str
) -> Tuple[int, int, str]:
    """Offset start/end del blocco appena appendato."""
    cur = str(before or "")
    start = len(cur) + (1 if cur.strip() else 0)  # newline se append
    if not cur.strip():
        start = 0
    else:
        start = len(cur.rstrip()) + 1
    end = start + len(appended_wrapped)
    return start, end, appended_wrapped
