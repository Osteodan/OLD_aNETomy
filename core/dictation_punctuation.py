# -*- coding: utf-8 -*-
"""
Punteggiatura per dettatura Web Speech (it-IT).

- Comandi vocali → simboli (punto, virgola, a capo, …) con confini di parola
  sicuri (es. «appunto» non diventa «ap.»).
- Light punctuator deterministico: solo maiuscole + punti prima di cue tipici,
  senza riscrivere il contenuto clinico.

Specchio client-side in ``api/smart_ui/templates/colloquio.html`` (stesse regole).
"""
from __future__ import annotations

import re
from typing import List, Tuple

# (pattern parlato, sostituzione). Ordine: frasi multi-parola prima di «punto».
_SPOKEN_COMMANDS: Tuple[Tuple[str, str], ...] = (
    (r"punto\s+e\s+virgola", ";"),
    (r"punto\s+interrogativo", "?"),
    (r"punto\s+esclamativo", "!"),
    (r"due\s+punti", ":"),
    (r"nuova\s+riga", "\n"),
    (r"a\s+capo", "\n"),
    (r"virgola", ","),
    (r"punto", "."),
)

# Cue di nuova frase (dopo run minuscolo): corpus-general IT.
_SENTENCE_CUES = (
    "poi",
    "quindi",
    "però",
    "pero",
    "comunque",
    "allora",
    "inoltre",
    "adesso",
    "ok",
    "okay",
    "infatti",
    "tuttavia",
)


_RX_ACQ_MARKER = re.compile(r"⟦[^⟧]*⟧")


def _protect_acq_markers(text: str) -> tuple[str, list[str]]:
    """Sostituisce temporaneamente marcatori ``⟦…⟧`` per non spezzarli con spazi dopo ``:``."""
    held: list[str] = []

    def _hold(m: re.Match) -> str:
        held.append(m.group(0))
        return f"\x00ACQ{len(held) - 1}\x00"

    return _RX_ACQ_MARKER.sub(_hold, text), held


def _restore_acq_markers(text: str, held: list[str]) -> str:
    out = text
    for i, raw in enumerate(held):
        out = out.replace(f"\x00ACQ{i}\x00", raw)
    return out


def apply_spoken_punctuation_commands(text: str) -> str:
    """
    Sostituisce comandi vocali di punteggiatura con i simboli corrispondenti.

    Case-insensitive, word-boundary safe (Unicode). Non mangia sottostringhe
    di parole reali («appunto», «puntuale», «virgolette»).
    """
    if not isinstance(text, str) or not text:
        return text if isinstance(text, str) else ""
    out, held = _protect_acq_markers(text)
    for spoken, symbol in _SPOKEN_COMMANDS:
        # Confine: non lettera/cifra/underscore Unicode prima/dopo.
        pat = re.compile(
            rf"(?<![\wÀ-ÿ]){spoken}(?![\wÀ-ÿ])",
            re.IGNORECASE | re.UNICODE,
        )
        out = pat.sub(symbol, out)
    # Spaziature tipiche dopo sostituzione: "parola ." → "parola."
    out = re.sub(r"\s+([.,;:!?])", r"\1", out)
    # Punto/virgola/… seguiti da lettera → spazio (salvo già a capo)
    out = re.sub(r"([.,;:!?])(?=[^\s\n.,;:!?])", r"\1 ", out)
    # Collassa spazi multipli ma preserva newline dei comandi a capo
    out = re.sub(r"[^\S\n]+", " ", out)
    out = re.sub(r" *\n *", "\n", out)
    out = _restore_acq_markers(out, held)
    return out.strip() if out.strip() == out else out


def _has_strong_punct(text: str) -> bool:
    return bool(re.search(r"[.!?]", text or ""))


def light_italian_punctuate(text: str, *, force: bool = False) -> str:
    """
    Punteggiatura leggera IT: capitalizza inizi frase; inserisce ``. `` prima
    di cue tipici (poi, quindi, però, …) se preceduti da run minuscolo.

    Se il testo ha già ``.?!`` e ``force`` è False, fa solo normalizzazione
    spazi/maiuscole dopo punteggiatura esistente (niente nuovi periodi).
    Non inventa parole né riscrive contenuto clinico.
    Protegge i marcatori acquisizione ``⟦mic:…⟧`` / ``⟦clinico⟧`` (niente
    ``⟦mic: clinico_o⟧`` da spazio-dopo-due-punti).
    """
    if not isinstance(text, str) or not text.strip():
        return text if isinstance(text, str) else ""

    t = text.replace("\r\n", "\n")
    t, held = _protect_acq_markers(t)
    t = apply_spoken_punctuation_commands(t)

    insert_periods = force or not _has_strong_punct(t)

    if insert_periods:
        # Cue come inizio nuova frase: "… destra quindi il …" → "… destra. Quindi il …"
        # Solo se prima del cue c'è una lettera minuscola (run continuo).
        cue_alt = "|".join(re.escape(c) for c in _SENTENCE_CUES)
        t = re.sub(
            rf"(?<=[a-zàèéìòù])\s+({cue_alt})\b",
            lambda m: ". " + m.group(1),
            t,
            flags=re.IGNORECASE,
        )

    # Spazio dopo punteggiatura mancante: "scomode.A"
    t = re.sub(r"([.!?])([A-ZÀÈÉÌÒÙa-zàèéìòù])", r"\1 \2", t)
    t = re.sub(r"([,;:])([^\s\d\n])", r"\1 \2", t)
    t = re.sub(r"[^\S\n]{2,}", " ", t)
    t = re.sub(r" +([,.;:!?])", r"\1", t)
    t = re.sub(r"([.!?]){2,}", r"\1", t)

    def _cap_after(m: re.Match) -> str:
        return m.group(1) + m.group(2).upper()

    t = re.sub(r"([.!?]\s+)([a-zàèéìòù])", _cap_after, t)
    t = re.sub(r"(^|\n)([a-zàèéìòù])", lambda m: m.group(1) + m.group(2).upper(), t)

    t = t.strip()
    if t and t[0].islower():
        t = t[0].upper() + t[1:]
    return _restore_acq_markers(t, held)


def punctuate_dictation_span(span: str, *, force: bool = False) -> str:
    """Entry point: comandi vocali + light punctuate sul tratto dettato."""
    return light_italian_punctuate(span or "", force=force)
