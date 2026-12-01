# -*- coding: utf-8 -*-
"""Troncatura del testo pre-analisi AI mantenendo il blocco «note operatore» in coda.

Include anche helper corpus-general per:
- troncare a confine di parola (mai a metà);
- riparare code mid-word / virgolette aperte da contesto S/grezzo quando unico.
"""

from __future__ import annotations

import re

# Deve coincidere con il separatore in
# `reingegnerizzazione_v2.application.colloquio_analysis_service.compose_testo_per_analisi`
_SEP_NOTE = "═══════════════════════════════════════════════════════════════════════════════════"
_MARKER_NOTE = "NOTE AGGIUNTIVE DELL'OPERATORE"

_OMISSIS = (
    "\n\n…[parte centrale del colloquio omessa per limite prompt; "
    "esame obiettivo e piano terapeutico spesso in coda]…\n\n"
)

_RX_ENDS_LETTER = re.compile(r"(?i)[a-zàèéìòù]$")
_RX_WORD_OK_END = re.compile(
    r"(?i)(?:zione|zioni|mente|ità|ità|amente|endo|ando|ato|ata|ati|ate|"
    r"ere|are|ire|oso|osa|ico|ica|allo|ella|enti|enza|enze|ione|"
    r"interno|esterno|destra|sinistra|diffusa|diffuso|severe|severa|"
    r"sbarello|ubriaca|ubriaco)\.?$"
)


def tronca_a_parola(s: str, n: int, *, ellipsis: bool = True) -> str:
    """Tronca a ``n`` caratteri senza spezzare l'ultima parola."""
    t = str(s or "").strip()
    if n <= 0:
        return ""
    if len(t) <= n:
        return t
    budget = max(1, n - (1 if ellipsis else 0))
    cut = t[:budget].rsplit(" ", 1)[0].strip(" -–—:;,.")
    if not cut:
        cut = t[:budget].strip()
    # Togli connettivi/articoli nudi lasciati a coda dal taglio
    cut = re.sub(
        r"(?i)(?:\s+|^)(?:ha|hanno|e|o|di|da|con|per|su|in|a|un|una|il|lo|la|i|gli|le|del|della|dei|delle)\s*$",
        "",
        cut,
    ).strip(" -–—:;,.")
    if not cut:
        cut = t[:budget].rsplit(" ", 1)[0].strip()
    if ellipsis and cut and len(cut) < len(t):
        return cut + "…"
    return cut


def coda_sembra_troncata(s: str) -> bool:
    """True se la coda sembra tagliata a metà parola o con virgoletta aperta."""
    t = str(s or "").strip()
    if not t or len(t) < 8:
        return False
    if t.endswith(("…", "...")):
        return True
    # Virgolette ASCII/tipografiche aperte senza chiusura
    if t.count('"') % 2 == 1:
        return True
    if t.count("\u201c") != t.count("\u201d"):
        return True
    if t.count("«") != t.count("»"):
        return True
    if not _RX_ENDS_LETTER.search(t):
        return False
    last = t.rsplit(None, 1)[-1].strip("\"'«»")
    if not last or len(last) < 2:
        return False
    if _RX_WORD_OK_END.search(last):
        return False
    if re.search(
        r"(?i)(?:maless|sbarel|svil|difficolt|sensibilit|instabilit|rigidit|"
        r"manipolaz|protrus|verticalizz)$",
        last,
    ):
        return True
    return len(t) >= 36 and len(last) <= 8


def ripara_coda_troncata_da_contesto(fragment: str, *contexts: str) -> str:
    """
    Se ``fragment`` è troncato a metà e un contesto contiene lo stesso prefisso
    con continuazione unica, completa fino a fine parola / chiusura virgolette /
    fine frase (max +80 char). Altrimenti restituisce il fragment originale.
    """
    raw = str(fragment or "").strip()
    if not raw or not coda_sembra_troncata(raw):
        return raw
    frag = raw.rstrip(".…").rstrip()
    if len(frag) < 10:
        return raw
    needle = frag.lower()
    completions: list[str] = []
    for ctx in contexts:
        c = str(ctx or "")
        if not c or len(c) < len(frag):
            continue
        low = c.lower()
        start = 0
        while True:
            i = low.find(needle, start)
            if i < 0:
                break
            j = i + len(frag)
            # Chiudi virgolette: ASCII " conta dispari; tipografiche open≠close
            close_quote = None
            if frag.count('"') % 2 == 1:
                close_quote = '"'
            elif frag.count("\u201c") > frag.count("\u201d"):
                close_quote = "\u201d"
            elif frag.count("«") > frag.count("»"):
                close_quote = "»"
            if close_quote:
                k = c.find(close_quote, j)
                if k >= 0 and k - j <= 48:
                    j = k + 1
                    m_tail = re.match(
                        r"""\s+o\s+di\s+essere\s+\w+""",
                        c[j : j + 40],
                        flags=re.I,
                    )
                    if m_tail:
                        j += m_tail.end()
            else:
                end = min(len(c), j + 80)
                chunk = c[j:end]
                m = re.match(r"[^\s.!;,?]+", chunk)
                if m:
                    j += m.end()
                if j < len(c) and c[j] in ".!?":
                    j += 1
            cand = c[i:j].strip()
            if len(cand) > len(frag) + 1 and not coda_sembra_troncata(cand):
                completions.append(cand)
            start = i + 1
    if not completions:
        return raw
    norms = {re.sub(r"\s+", " ", x.lower()).strip(" .") for x in completions}
    if len(norms) != 1:
        return raw
    best = max(completions, key=len)
    return best


def _indice_inizio_blocco_note(testo: str) -> int | None:
    """
    Posizione del primo carattere del blocco note composto (linea ═══ prima di NOTE…),
    usando l'ultima occorrenza nel testo (formato generato dall'app ha una sola sezione in coda).
    """
    if not testo:
        return None
    tl = testo.lower()
    ml = _MARKER_NOTE.lower()
    last = -1
    pos = 0
    while True:
        i = tl.find(ml, pos)
        if i < 0:
            break
        last = i
        pos = i + 1
    if last < 0:
        return None
    before = testo[:last]
    idx_sep = before.rfind(_SEP_NOTE)
    if idx_sep >= 0:
        return idx_sep
    return last


def _head_tail(body: str, room: int) -> str:
    """Conserva inizio (anamnesi) + coda (esame/piano) entro `room` caratteri."""
    if room <= 0:
        return ""
    if len(body) <= room:
        return body
    sep = _OMISSIS
    inner = room - len(sep)
    if inner < 2000:
        return body[:room]
    head_room = inner // 2
    tail_room = inner - head_room
    head = body[:head_room]
    tail = body[-tail_room:]
    last_nl = head.rfind("\n")
    if last_nl >= max(0, head_room * 2 // 3):
        head = head[: last_nl + 1]
    first_nl = tail.find("\n")
    if first_nl >= 0 and first_nl < tail_room // 4:
        tail = tail[first_nl + 1 :]
    return head + sep + tail


def trunca_testo_preservando_note_operatore(testo: str, limite: int) -> str:
    """
    Se `testo` supera `limite` caratteri, tronca preferendo conservare per intero il blocco
    «NOTE AGGIUNTIVE DELL'OPERATORE» (e separatori adiacenti) e, sul corpo colloquio,
    **inizio + coda** (anamnesi + esame/piano in seduta), non solo l'inizio.

    Se il blocco note non è presente, comportamento head+tail sul testo intero.
    Se le sole note superano `limite`, si conserva l'inizio del blocco (intestazione + prime righe),
    così restano riconoscibili ``NOTE AGGIUNTIVE DELL'OPERATORE`` e il contesto per il modello.
    """
    if not testo:
        return ""
    if limite <= 0:
        return ""
    if len(testo) <= limite:
        return testo

    block_start = _indice_inizio_blocco_note(testo)
    if block_start is None:
        return _head_tail(testo, limite)

    notes_block = testo[block_start:]
    n_notes = len(notes_block)
    if n_notes >= limite:
        return notes_block[:limite]

    room = limite - n_notes
    colloquio = testo[:block_start]
    if len(colloquio) <= room:
        return colloquio + notes_block

    return _head_tail(colloquio, room) + notes_block
